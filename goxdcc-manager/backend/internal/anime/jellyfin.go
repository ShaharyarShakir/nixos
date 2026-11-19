package anime

import (
	"context"
	"encoding/json"
	"fmt"
	"io"
	"net/http"
	"net/url"
	"strings"
	"time"
)

type jellyfinClient struct {
	baseURL string
	apiKey  string
	userID  string
	http    *http.Client
}

func newJellyfinClient(baseURL, apiKey, userID string) *jellyfinClient {
	return &jellyfinClient{
		baseURL: strings.TrimRight(baseURL, "/"),
		apiKey:  apiKey,
		userID:  userID,
		http:    &http.Client{Timeout: 10 * time.Second},
	}
}

func (j *jellyfinClient) configured() bool {
	return j.baseURL != "" && j.apiKey != ""
}

type jellyfinItemsResponse struct {
	Items []struct {
		ID          string            `json:"Id"`
		Name        string            `json:"Name"`
		Type        string            `json:"Type"`
		ProviderIDs map[string]string `json:"ProviderIds"`
		ChildCount  int               `json:"ChildCount"`
	} `json:"Items"`
}

// listSeries reads Jellyfin's series library for the mapping screen.
func (j *jellyfinClient) listSeries(ctx context.Context) ([]JellyfinSeries, error) {
	if !j.configured() {
		return []JellyfinSeries{}, nil
	}
	query := url.Values{}
	query.Set("IncludeItemTypes", "Series")
	query.Set("Recursive", "true")
	query.Set("Fields", "ProviderIds,ChildCount")
	query.Set("Limit", "1000")

	var payload jellyfinItemsResponse
	if err := j.getJSON(ctx, "/Items", query, &payload); err != nil {
		return nil, err
	}
	items := make([]JellyfinSeries, 0, len(payload.Items))
	for _, entry := range payload.Items {
		if entry.ID == "" || !strings.EqualFold(entry.Type, "Series") {
			continue
		}
		providers := make(map[string]string, len(entry.ProviderIDs))
		for key, value := range entry.ProviderIDs {
			providers[strings.ToLower(key)] = value
		}
		items = append(items, JellyfinSeries{
			ID:          entry.ID,
			Name:        entry.Name,
			ProviderIDs: providers,
		})
	}
	return items, nil
}

type jellyfinItemResponse struct {
	UserData *struct {
		Played                bool  `json:"Played"`
		PlaybackPositionTicks int64 `json:"PlaybackPositionTicks"`
		PlayCount             int   `json:"PlayCount"`
	} `json:"UserData"`
}

// itemUserData reads Jellyfin's authoritative played flag and resume position.
func (j *jellyfinClient) itemUserData(ctx context.Context, itemID string) (bool, int64, bool, error) {
	if !j.configured() || j.userID == "" || itemID == "" {
		return false, 0, false, nil
	}
	endpoint := fmt.Sprintf("/Users/%s/Items/%s", url.PathEscape(j.userID), url.PathEscape(itemID))
	var payload jellyfinItemResponse
	if err := j.getJSON(ctx, endpoint, nil, &payload); err != nil {
		return false, 0, false, err
	}
	if payload.UserData == nil {
		return false, 0, false, nil
	}
	return payload.UserData.Played, payload.UserData.PlaybackPositionTicks, true, nil
}

func (j *jellyfinClient) getJSON(ctx context.Context, path string, query url.Values, target any) error {
	endpoint := j.baseURL + path
	if len(query) > 0 {
		endpoint += "?" + query.Encode()
	}
	req, err := http.NewRequestWithContext(ctx, http.MethodGet, endpoint, nil)
	if err != nil {
		return err
	}
	req.Header.Set("X-Emby-Token", j.apiKey)
	req.Header.Set("Accept", "application/json")
	resp, err := j.http.Do(req)
	if err != nil {
		return fmt.Errorf("Jellyfin request failed")
	}
	defer resp.Body.Close()
	if resp.StatusCode != http.StatusOK {
		return fmt.Errorf("Jellyfin request failed (status %d)", resp.StatusCode)
	}
	return json.NewDecoder(io.LimitReader(resp.Body, 4<<20)).Decode(target)
}
