package anime

import (
	"context"
	"encoding/json"
	"errors"
	"fmt"
	"io"
	"net/http"
	"net/url"
	"strconv"
	"strings"
	"sync"
	"time"
)

const (
	malAuthorizeURL = "https://myanimelist.net/v1/oauth2/authorize"
	malTokenURL     = "https://myanimelist.net/v1/oauth2/token"
	malAPIURL       = "https://api.myanimelist.net/v2"
)

var (
	errMALUnauthorized              = errors.New("mal_unauthorized")
	errMALRateLimited               = errors.New("mal_rate_limited")
	errMALNotConfigured             = errors.New("mal_not_configured")
	errMALInvalidClient             = errors.New("mal_invalid_client")
	errMALCredentialCheckIncomplete = errors.New("mal_credential_check_incomplete")

	// ErrMALNotConfigured indicates that no OAuth client credentials are available.
	ErrMALNotConfigured = errMALNotConfigured
	// ErrMALUnauthorized indicates expired or missing MAL credentials.
	ErrMALUnauthorized = errMALUnauthorized
	// ErrMALRateLimited indicates that MAL asked the client to slow down.
	ErrMALRateLimited = errMALRateLimited
	// ErrMALCredentialsManaged indicates that credentials are supplied by the
	// service environment and cannot be replaced from the web UI.
	ErrMALCredentialsManaged = errors.New("mal_credentials_managed")
	// ErrMALCredentialsUnreadable indicates that stored credentials cannot be
	// decrypted, usually because the token encryption key changed.
	ErrMALCredentialsUnreadable = errors.New("mal_credentials_unreadable")
)

type malClient struct {
	clientID     string
	clientSecret string
	redirectURI  string
	http         *http.Client
	limiter      *rateLimiter
}

// malCredentials is the effective OAuth client credential pair in memory. It
// is assembled from the environment or from decrypted web-stored values.
type malCredentials struct {
	ClientID     string
	ClientSecret string
	Source       string
	UpdatedAt    string
}

func (c malCredentials) configured() bool {
	return strings.TrimSpace(c.ClientID) != "" && strings.TrimSpace(c.ClientSecret) != ""
}

// hint returns a non-reversible label for display. Short or empty identifiers
// are hidden completely rather than partially exposed.
func (c malCredentials) hint() string {
	id := strings.TrimSpace(c.ClientID)
	if len(id) <= 4 {
		return ""
	}
	return "••••" + id[len(id)-4:]
}

type malTokens struct {
	AccessToken  string
	RefreshToken string
	TokenType    string
	ExpiresAt    time.Time
}

type malUser struct {
	ID   int64  `json:"id"`
	Name string `json:"name"`
}

type tokenResponse struct {
	TokenType    string `json:"token_type"`
	AccessToken  string `json:"access_token"`
	RefreshToken string `json:"refresh_token"`
	ExpiresIn    int64  `json:"expires_in"`
}

func newMALClient(clientID, clientSecret, redirectURI string) *malClient {
	return &malClient{
		clientID:     clientID,
		clientSecret: clientSecret,
		redirectURI:  redirectURI,
		http:         &http.Client{Timeout: 20 * time.Second},
		limiter:      newRateLimiter(3),
	}
}

func (m *malClient) configured() bool {
	return m.clientID != "" && m.clientSecret != ""
}

// withCredentials returns a client that shares the HTTP transport and rate
// limiter but uses a specific credential pair. The original client stays
// unchanged so concurrent requests cannot overwrite each other's credentials.
func (m *malClient) withCredentials(credentials malCredentials) *malClient {
	copy := *m
	copy.clientID = strings.TrimSpace(credentials.ClientID)
	copy.clientSecret = strings.TrimSpace(credentials.ClientSecret)
	return &copy
}

// checkCredentials validates an OAuth client pair without authorising a user.
// MAL authenticates the client before validating the synthetic authorization
// code, so a rejected client and an accepted client with an invalid code can
// be distinguished without requesting any account scope.
func (m *malClient) checkCredentials(ctx context.Context) error {
	if !m.configured() {
		return errMALNotConfigured
	}
	form := url.Values{}
	form.Set("grant_type", "authorization_code")
	form.Set("code", "credential_check")
	form.Set("redirect_uri", m.redirectURI)
	form.Set("code_verifier", "credential_check")

	req, err := http.NewRequestWithContext(ctx, http.MethodPost, malTokenURL, strings.NewReader(form.Encode()))
	if err != nil {
		return err
	}
	req.Header.Set("Content-Type", "application/x-www-form-urlencoded")
	req.SetBasicAuth(m.clientID, m.clientSecret)

	resp, err := m.http.Do(req)
	if err != nil {
		return fmt.Errorf("MAL could not be reached")
	}
	defer resp.Body.Close()

	var payload struct {
		Error string `json:"error"`
	}
	_ = json.NewDecoder(io.LimitReader(resp.Body, 8<<10)).Decode(&payload)
	code := strings.ToLower(strings.TrimSpace(payload.Error))

	switch {
	case resp.StatusCode == http.StatusUnauthorized || code == "invalid_client" || strings.Contains(code, "client"):
		return errMALInvalidClient
	case resp.StatusCode == http.StatusBadRequest:
		// The client authenticated successfully; MAL rejected only the
		// deliberately invalid authorization code.
		return nil
	default:
		return errMALCredentialCheckIncomplete
	}
}

// authorizationURL builds the MAL OAuth URL. MAL currently supports plain
// PKCE, so the verifier is also the challenge.
func (m *malClient) authorizationURL(state, verifier string) string {
	query := url.Values{}
	query.Set("response_type", "code")
	query.Set("client_id", m.clientID)
	query.Set("state", state)
	query.Set("redirect_uri", m.redirectURI)
	query.Set("code_challenge", verifier)
	query.Set("code_challenge_method", "plain")
	return malAuthorizeURL + "?" + query.Encode()
}

func (m *malClient) exchangeCode(ctx context.Context, code, verifier string) (malTokens, error) {
	form := url.Values{}
	form.Set("grant_type", "authorization_code")
	form.Set("code", code)
	form.Set("redirect_uri", m.redirectURI)
	form.Set("code_verifier", verifier)
	return m.requestToken(ctx, form)
}

func (m *malClient) refreshToken(ctx context.Context, refresh string) (malTokens, error) {
	form := url.Values{}
	form.Set("grant_type", "refresh_token")
	form.Set("refresh_token", refresh)
	return m.requestToken(ctx, form)
}

func (m *malClient) requestToken(ctx context.Context, form url.Values) (malTokens, error) {
	req, err := http.NewRequestWithContext(ctx, http.MethodPost, malTokenURL, strings.NewReader(form.Encode()))
	if err != nil {
		return malTokens{}, err
	}
	req.Header.Set("Content-Type", "application/x-www-form-urlencoded")
	req.SetBasicAuth(m.clientID, m.clientSecret)

	resp, err := m.http.Do(req)
	if err != nil {
		return malTokens{}, fmt.Errorf("MAL token request failed")
	}
	defer resp.Body.Close()
	if resp.StatusCode != http.StatusOK {
		return malTokens{}, parseMALStatus(resp, "MAL token request failed")
	}

	var payload tokenResponse
	if err := json.NewDecoder(io.LimitReader(resp.Body, 1<<20)).Decode(&payload); err != nil {
		return malTokens{}, fmt.Errorf("MAL token response was invalid")
	}
	if payload.AccessToken == "" {
		return malTokens{}, fmt.Errorf("MAL token response did not include an access token")
	}
	expiresIn := payload.ExpiresIn
	if expiresIn <= 0 {
		expiresIn = 3600
	}
	return malTokens{
		AccessToken:  payload.AccessToken,
		RefreshToken: payload.RefreshToken,
		TokenType:    payload.TokenType,
		ExpiresAt:    time.Now().Add(time.Duration(expiresIn) * time.Second),
	}, nil
}

func (m *malClient) currentUser(ctx context.Context, accessToken string) (malUser, error) {
	var user malUser
	err := m.getJSON(ctx, malAPIURL+"/users/@me", accessToken, nil, &user)
	return user, err
}

type malListResponse struct {
	Data []struct {
		Node struct {
			ID          int64  `json:"id"`
			Title       string `json:"title"`
			MediaType   string `json:"media_type"`
			Status      string `json:"status"`
			NumEpisodes int    `json:"num_episodes"`
			MainPicture struct {
				Medium string `json:"medium"`
				Large  string `json:"large"`
			} `json:"main_picture"`
			AlternativeTitles struct {
				Synonyms []string `json:"synonyms"`
				English  []string `json:"english"`
				Japanese []string `json:"japanese"`
			} `json:"alternative_titles"`
		} `json:"node"`
		ListStatus struct {
			Status             string `json:"status"`
			NumEpisodesWatched int    `json:"num_episodes_watched"`
			Score              int    `json:"score"`
			UpdatedAt          string `json:"updated_at"`
		} `json:"list_status"`
	} `json:"data"`
	Paging struct {
		Next string `json:"next"`
	} `json:"paging"`
}

func (m *malClient) animeList(ctx context.Context, accessToken string) ([]LibraryItem, error) {
	items := make([]LibraryItem, 0)
	next := malAPIURL + "/users/@me/animelist"
	fields := url.Values{}
	fields.Set("fields", "id,title,main_picture,media_type,status,num_episodes,list_status,alternative_titles")
	fields.Set("limit", "100")
	next += "?" + fields.Encode()

	for next != "" {
		var page malListResponse
		if err := m.getJSON(ctx, next, accessToken, nil, &page); err != nil {
			return nil, err
		}
		for _, entry := range page.Data {
			alternatives := make([]string, 0, len(entry.Node.AlternativeTitles.Synonyms)+len(entry.Node.AlternativeTitles.English)+len(entry.Node.AlternativeTitles.Japanese))
			alternatives = append(alternatives, entry.Node.AlternativeTitles.Synonyms...)
			alternatives = append(alternatives, entry.Node.AlternativeTitles.English...)
			alternatives = append(alternatives, entry.Node.AlternativeTitles.Japanese...)
			picture := entry.Node.MainPicture.Large
			if picture == "" {
				picture = entry.Node.MainPicture.Medium
			}
			items = append(items, LibraryItem{
				MALID:             entry.Node.ID,
				Title:             entry.Node.Title,
				MediaType:         entry.Node.MediaType,
				ListStatus:        entry.ListStatus.Status,
				WatchedEpisodes:   entry.ListStatus.NumEpisodesWatched,
				TotalEpisodes:     entry.Node.NumEpisodes,
				Score:             entry.ListStatus.Score,
				MainPictureURL:    picture,
				AlternativeTitles: alternatives,
				UpdatedAt:         entry.ListStatus.UpdatedAt,
			})
		}
		next = page.Paging.Next
		if err := ctx.Err(); err != nil {
			return nil, err
		}
	}
	return items, nil
}

type malAnimeDetail struct {
	Title        string `json:"title"`
	NumEpisodes  int    `json:"num_episodes"`
	MyListStatus *struct {
		Status             string `json:"status"`
		NumEpisodesWatched int    `json:"num_episodes_watched"`
	} `json:"my_list_status"`
}

func (m *malClient) animeProgress(ctx context.Context, accessToken string, malID int64) (int, string, int, string, error) {
	endpoint := fmt.Sprintf("%s/anime/%d", malAPIURL, malID)
	params := url.Values{}
	params.Set("fields", "title,num_episodes,my_list_status{status,num_episodes_watched}")
	var detail malAnimeDetail
	if err := m.getJSON(ctx, endpoint, accessToken, params, &detail); err != nil {
		return 0, "", 0, "", err
	}
	status := "plan_to_watch"
	watched := 0
	if detail.MyListStatus != nil {
		if detail.MyListStatus.Status != "" {
			status = detail.MyListStatus.Status
		}
		watched = detail.MyListStatus.NumEpisodesWatched
	}
	return watched, status, detail.NumEpisodes, detail.Title, nil
}

func (m *malClient) updateProgress(ctx context.Context, accessToken string, malID int64, watched int, status string) error {
	endpoint := fmt.Sprintf("%s/anime/%d/my_list_status", malAPIURL, malID)
	form := url.Values{}
	form.Set("status", status)
	form.Set("num_watched_episodes", strconv.Itoa(watched))
	return m.submitForm(ctx, endpoint, accessToken, form)
}

func (m *malClient) getJSON(ctx context.Context, endpoint, accessToken string, params url.Values, target any) error {
	requestURL := endpoint
	if params != nil && len(params) > 0 {
		separator := "?"
		if strings.Contains(endpoint, "?") {
			separator = "&"
		}
		requestURL += separator + params.Encode()
	}
	if err := m.limiter.wait(ctx); err != nil {
		return err
	}
	req, err := http.NewRequestWithContext(ctx, http.MethodGet, requestURL, nil)
	if err != nil {
		return err
	}
	req.Header.Set("Authorization", "Bearer "+accessToken)
	return m.do(req, target)
}

func (m *malClient) submitForm(ctx context.Context, endpoint, accessToken string, form url.Values) error {
	if err := m.limiter.wait(ctx); err != nil {
		return err
	}
	req, err := http.NewRequestWithContext(ctx, http.MethodPut, endpoint, strings.NewReader(form.Encode()))
	if err != nil {
		return err
	}
	req.Header.Set("Authorization", "Bearer "+accessToken)
	req.Header.Set("Content-Type", "application/x-www-form-urlencoded")
	var target json.RawMessage
	return m.do(req, &target)
}

func (m *malClient) do(req *http.Request, target any) error {
	resp, err := m.http.Do(req)
	if err != nil {
		return fmt.Errorf("MAL API request failed")
	}
	defer resp.Body.Close()
	if resp.StatusCode == http.StatusTooManyRequests {
		if delay := retryAfter(resp.Header.Get("Retry-After")); delay > 0 {
			if delay > 60*time.Second {
				delay = 60 * time.Second
			}
			select {
			case <-req.Context().Done():
				return req.Context().Err()
			case <-time.After(delay):
			}
		}
		return errMALRateLimited
	}
	if resp.StatusCode == http.StatusUnauthorized {
		return errMALUnauthorized
	}
	if resp.StatusCode < 200 || resp.StatusCode >= 300 {
		return parseMALStatus(resp, "MAL API request failed")
	}
	if target == nil {
		return nil
	}
	return json.NewDecoder(io.LimitReader(resp.Body, 4<<20)).Decode(target)
}

func parseMALStatus(resp *http.Response, prefix string) error {
	var payload struct {
		Error   string `json:"error"`
		Message string `json:"message"`
	}
	_ = json.NewDecoder(io.LimitReader(resp.Body, 8<<10)).Decode(&payload)
	code := payload.Error
	if code == "" {
		code = strconv.Itoa(resp.StatusCode)
	}
	message := payload.Message
	if message == "" || strings.Contains(strings.ToLower(message), "token") {
		message = "request rejected"
	}
	return fmt.Errorf("%s (%s: %s)", prefix, code, message)
}

func retryAfter(raw string) time.Duration {
	trimmed := strings.TrimSpace(raw)
	if trimmed == "" {
		return 0
	}
	if seconds, err := strconv.Atoi(trimmed); err == nil && seconds > 0 {
		return time.Duration(seconds) * time.Second
	}
	if when, err := http.ParseTime(trimmed); err == nil {
		return time.Until(when)
	}
	return 0
}

type rateLimiter struct {
	mu       sync.Mutex
	interval time.Duration
	last     time.Time
}

func newRateLimiter(perSecond int) *rateLimiter {
	if perSecond < 1 {
		perSecond = 1
	}
	return &rateLimiter{interval: time.Second / time.Duration(perSecond)}
}

func (r *rateLimiter) wait(ctx context.Context) error {
	r.mu.Lock()
	defer r.mu.Unlock()
	now := time.Now()
	if wait := r.last.Add(r.interval).Sub(now); wait > 0 {
		r.mu.Unlock()
		timer := time.NewTimer(wait)
		defer timer.Stop()
		select {
		case <-ctx.Done():
			r.mu.Lock()
			return ctx.Err()
		case <-timer.C:
			r.mu.Lock()
		}
		now = time.Now()
	}
	r.last = now
	return nil
}
