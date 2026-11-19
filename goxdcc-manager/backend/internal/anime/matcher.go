package anime

import (
	"context"
	"fmt"
	"sort"
	"strconv"
	"strings"
	"unicode"
)

type identification struct {
	MALID       int64
	Title       string
	Confidence  float64
	Source      string
	Reason      string
	EpisodeType string
	EpisodeNo   int
	ProviderHit bool
	Ambiguous   bool
}

type candidate struct {
	MALID      int64
	Title      string
	Confidence float64
	Source     string
	Reason     string
}

// identify resolves a Jellyfin series to a MAL entry using Shoko metadata,
// provider IDs and the imported MAL library. It never returns a high-confidence
// result for an ambiguous title.
func (s *Service) identify(ctx context.Context, series JellyfinSeries, season, episode int, episodeTitle string, library []LibraryItem) (identification, error) {
	result := identification{EpisodeNo: episode, EpisodeType: "episode"}

	if s.shoko != nil && s.shoko.configured() {
		if resolved, err := s.identifyWithShoko(ctx, series, season, episode, episodeTitle, library); err == nil && resolved.MALID > 0 {
			result = resolved
		}
	}

	if result.MALID == 0 && len(library) > 0 {
		resolved := identifyWithLibrary(series.Name, season, episode, library, s.currentMinConfidence())
		if resolved.MALID > 0 {
			result = resolved
		}
	}

	if season == 0 {
		result.EpisodeType = "special"
	}
	if result.Confidence < s.currentMinConfidence() {
		result.MALID = 0
		if result.Reason == "" {
			result.Reason = "identification confidence is below the configured minimum"
		}
	}
	return result, nil
}

func (s *Service) identifyWithShoko(ctx context.Context, series JellyfinSeries, season, episode int, episodeTitle string, library []LibraryItem) (identification, error) {
	candidates, err := s.shoko.searchSeries(ctx, series.Name)
	if err != nil || len(candidates) == 0 {
		return identification{}, fmt.Errorf("no Shoko candidates")
	}

	sort.SliceStable(candidates, func(i, j int) bool {
		return shokoScore(candidates[i], series.ProviderIDs, series.Name) > shokoScore(candidates[j], series.ProviderIDs, series.Name)
	})

	best := candidates[0]
	score := shokoScore(best, series.ProviderIDs, series.Name)
	providerHit := providerMatch(series.ProviderIDs, best)
	second := 0.0
	if len(candidates) > 1 {
		second = shokoScore(candidates[1], series.ProviderIDs, series.Name)
	}
	if !providerHit && len(candidates) > 1 && second >= score-0.03 {
		return identification{
			Confidence: score,
			Reason:     "Shoko returned multiple similarly titled series",
			Ambiguous:  true,
			Source:     "shoko",
		}, nil
	}

	malID, title, reason := chooseShokoMALID(best, library, series.Name)
	if malID == 0 {
		return identification{
			Confidence: score,
			Reason:     "Shoko series did not expose an unambiguous MAL ID",
			Ambiguous:  true,
			Source:     "shoko",
		}, nil
	}

	episodeType, episodeNo, episodeReason := s.shokoEpisodeType(ctx, best.IDs.ID, season, episode, episodeTitle)
	confidence := score
	if !providerHit {
		confidence -= 0.05
	}
	if confidence > 0.99 {
		confidence = 0.99
	}
	if reason != "" {
		episodeReason = reason + "; " + episodeReason
	}
	return identification{
		MALID:       malID,
		Title:       title,
		Confidence:  confidence,
		Source:      "shoko",
		Reason:      strings.TrimSuffix(episodeReason, "; "),
		EpisodeType: episodeType,
		EpisodeNo:   episodeNo,
		ProviderHit: providerHit,
	}, nil
}

// confirmEpisodeType uses Shoko to verify whether an episode is a main episode
// or a special when a mapping already exists.
func (s *Service) confirmEpisodeType(ctx context.Context, series JellyfinSeries, season, episode int, episodeTitle string) string {
	if s.shoko == nil || !s.shoko.configured() {
		return ""
	}
	candidates, err := s.shoko.searchSeries(ctx, series.Name)
	if err != nil || len(candidates) == 0 {
		return ""
	}
	sort.SliceStable(candidates, func(i, j int) bool {
		return shokoScore(candidates[i], series.ProviderIDs, series.Name) > shokoScore(candidates[j], series.ProviderIDs, series.Name)
	})
	best := candidates[0]
	if !providerMatch(series.ProviderIDs, best) && len(candidates) > 1 {
		return ""
	}
	kind, _, _ := s.shokoEpisodeType(ctx, best.IDs.ID, season, episode, episodeTitle)
	return kind
}

func shokoScore(series shokoSeries, providers map[string]string, name string) float64 {
	score := 0.35
	if providerMatch(providers, series) {
		score += 0.35
	}
	if series.ExactMatch {
		score += 0.15
	}
	similarity := titleSimilarity(series.Name, name)
	score += similarity * 0.15
	if series.AniDB != nil && series.AniDB.Type != "" && strings.EqualFold(series.AniDB.Type, "TV") {
		score += 0.02
	}
	if score > 1 {
		score = 1
	}
	return score
}

func chooseShokoMALID(series shokoSeries, library []LibraryItem, seriesName string) (int64, string, string) {
	ids := append([]int(nil), series.IDs.MAL...)
	if len(ids) == 0 {
		return 0, "", "Shoko has no MAL ID for this series"
	}
	if len(ids) == 1 {
		for _, item := range library {
			if item.MALID == int64(ids[0]) {
				return item.MALID, item.Title, ""
			}
		}
		return int64(ids[0]), series.Name, "MAL ID came from Shoko and was not in the imported library"
	}

	matches := make([]LibraryItem, 0, len(ids))
	for _, item := range library {
		for _, id := range ids {
			if item.MALID == int64(id) {
				matches = append(matches, item)
			}
		}
	}
	if len(matches) == 1 {
		return matches[0].MALID, matches[0].Title, "selected the Shoko MAL ID present in your library"
	}
	return 0, "", "Shoko listed multiple MAL IDs and none was uniquely present in your library"
}

func (s *Service) shokoEpisodeType(ctx context.Context, shokoID, season, episode int, episodeTitle string) (string, int, string) {
	episodes, err := s.shoko.seriesEpisodes(ctx, shokoID)
	if err != nil || len(episodes) == 0 {
		if season == 0 {
			return "special", episode, "episode type could not be confirmed by Shoko"
		}
		return "episode", episode, "episode type could not be confirmed by Shoko"
	}

	kind, number, reason := matchShokoEpisode(episodes, season, episode, episodeTitle)
	if kind == "" {
		if season == 0 {
			return "special", episode, "no matching Shoko episode was found"
		}
		return "episode", episode, "no matching Shoko episode was found"
	}
	return kind, number, reason
}

func matchShokoEpisode(episodes []shokoEpisode, season, episode int, episodeTitle string) (string, int, string) {
	wantedType := "Episode"
	if season == 0 {
		wantedType = ""
	}

	var fallback shokoEpisode
	for _, candidate := range episodes {
		if candidate.AniDB == nil {
			continue
		}
		if episodeTitle != "" && strings.EqualFold(strings.TrimSpace(candidate.Name), strings.TrimSpace(episodeTitle)) {
			return episodeKind(candidate.AniDB.Type), candidate.AniDB.EpisodeNumber, "matched by episode title"
		}
		if fallback.AniDB == nil {
			fallback = candidate
		}
		if season == 0 && candidate.AniDB.EpisodeNumber == episode && !strings.EqualFold(candidate.AniDB.Type, "Episode") {
			return episodeKind(candidate.AniDB.Type), candidate.AniDB.EpisodeNumber, "matched as a special by Shoko"
		}
		if season > 0 && candidate.AniDB.EpisodeNumber == episode && strings.EqualFold(candidate.AniDB.Type, wantedType) {
			return "episode", candidate.AniDB.EpisodeNumber, "matched as a main episode by Shoko"
		}
	}
	if fallback.AniDB != nil {
		return episodeKind(fallback.AniDB.Type), fallback.AniDB.EpisodeNumber, "used Shoko's best available episode match"
	}
	return "", 0, ""
}

func episodeKind(anidbType string) string {
	if strings.EqualFold(anidbType, "Episode") {
		return "episode"
	}
	return "special"
}

func identifyWithLibrary(name string, season, episode int, library []LibraryItem, minConfidence float64) identification {
	candidates := make([]candidate, 0, len(library))
	for _, item := range library {
		score, reason := libraryScore(name, item)
		if score > 0 {
			candidates = append(candidates, candidate{
				MALID:      item.MALID,
				Title:      item.Title,
				Confidence: score,
				Source:     "mal_library",
				Reason:     reason,
			})
		}
	}
	sort.SliceStable(candidates, func(i, j int) bool {
		if candidates[i].Confidence == candidates[j].Confidence {
			return candidates[i].MALID < candidates[j].MALID
		}
		return candidates[i].Confidence > candidates[j].Confidence
	})
	if len(candidates) == 0 {
		return identification{}
	}
	best := candidates[0]
	ambiguous := len(candidates) > 1 && candidates[1].Confidence >= best.Confidence-0.04
	if ambiguous {
		return identification{
			Confidence: best.Confidence,
			Reason:     "multiple MAL titles matched closely",
			Source:     "mal_library",
			Ambiguous:  true,
		}
	}
	if best.Confidence < minConfidence {
		return identification{
			Confidence: best.Confidence,
			Reason:     "title similarity is below the configured minimum",
			Source:     "mal_library",
		}
	}
	kind := "episode"
	if season == 0 {
		kind = "special"
	}
	return identification{
		MALID:       best.MALID,
		Title:       best.Title,
		Confidence:  best.Confidence,
		Source:      "mal_library",
		Reason:      best.Reason,
		EpisodeType: kind,
		EpisodeNo:   episode,
	}
}

func libraryScore(name string, item LibraryItem) (float64, string) {
	titles := append([]string{item.Title}, item.AlternativeTitles...)
	best := 0.0
	reason := ""
	for _, title := range titles {
		normalized := normalizeTitle(title)
		if normalized == "" {
			continue
		}
		query := normalizeTitle(name)
		if query == "" {
			continue
		}
		score := 0.0
		switch {
		case normalized == query:
			score = 0.96
			reason = "exact normalized title match"
		case strings.Contains(normalized, query) || strings.Contains(query, normalized):
			score = 0.82
			reason = "one normalized title contains the other"
		default:
			score = titleSimilarity(normalized, query) * 0.8
			reason = "title similarity"
		}
		if score > best {
			best = score
		}
	}
	return best, reason
}

// suggestions produces UI candidates without writing any mapping.
func (s *Service) suggestions(ctx context.Context, series JellyfinSeries, season int) ([]MappingSuggestion, error) {
	library, err := s.store.ListLibrary(ctx, "", "")
	if err != nil {
		return nil, err
	}
	items := make([]MappingSuggestion, 0)

	if s.shoko != nil && s.shoko.configured() {
		candidates, err := s.shoko.searchSeries(ctx, series.Name)
		if err == nil {
			sort.SliceStable(candidates, func(i, j int) bool {
				return shokoScore(candidates[i], series.ProviderIDs, series.Name) > shokoScore(candidates[j], series.ProviderIDs, series.Name)
			})
			for _, candidate := range candidates {
				score := shokoScore(candidate, series.ProviderIDs, series.Name)
				for _, malID := range candidate.IDs.MAL {
					title := candidate.Name
					for _, item := range library {
						if item.MALID == int64(malID) {
							title = item.Title
						}
					}
					items = append(items, MappingSuggestion{
						MALID:       int64(malID),
						Title:       title,
						Confidence:  score,
						Source:      "shoko",
						Reason:      "Shoko series metadata",
						SeasonMatch: season >= 0,
					})
				}
			}
		}
	}

	for _, item := range library {
		score, reason := libraryScore(series.Name, item)
		if score >= 0.3 {
			items = append(items, MappingSuggestion{
				MALID:       item.MALID,
				Title:       item.Title,
				Confidence:  score,
				Source:      "mal_library",
				Reason:      reason,
				SeasonMatch: false,
			})
		}
	}

	sort.SliceStable(items, func(i, j int) bool {
		if items[i].Confidence == items[j].Confidence {
			return items[i].MALID < items[j].MALID
		}
		return items[i].Confidence > items[j].Confidence
	})
	seen := make(map[int64]struct{}, len(items))
	unique := make([]MappingSuggestion, 0, len(items))
	for _, item := range items {
		if _, ok := seen[item.MALID]; ok {
			continue
		}
		seen[item.MALID] = struct{}{}
		unique = append(unique, item)
	}
	return unique, nil
}

func normalizeTitle(value string) string {
	value = strings.ToLower(strings.TrimSpace(value))
	value = stripParentheses(value)
	value = strings.NewReplacer(
		"season", " ", "cour", " ", "tv", " ", "bd", " ", "dub", " ", "sub", " ",
		"-", " ", "_", " ", ".", " ", ",", " ", "!", " ", "?", " ", "'", "", "’", "",
	).Replace(value)
	var builder strings.Builder
	lastSpace := false
	for _, r := range value {
		if unicode.IsLetter(r) || unicode.IsDigit(r) {
			builder.WriteRune(r)
			lastSpace = false
			continue
		}
		if !lastSpace {
			builder.WriteByte(' ')
			lastSpace = true
		}
	}
	return strings.TrimSpace(builder.String())
}

func stripParentheses(value string) string {
	var builder strings.Builder
	depth := 0
	for _, r := range value {
		switch r {
		case '(', '[', '{':
			depth++
		case ')', ']', '}':
			if depth > 0 {
				depth--
			}
		default:
			if depth == 0 {
				builder.WriteRune(r)
			}
		}
	}
	return builder.String()
}

func titleSimilarity(left, right string) float64 {
	if left == right {
		return 1
	}
	if left == "" || right == "" {
		return 0
	}
	leftTokens := tokens(left)
	rightTokens := tokens(right)
	intersection := 0
	for token := range leftTokens {
		if _, ok := rightTokens[token]; ok {
			intersection++
		}
	}
	union := len(leftTokens) + len(rightTokens) - intersection
	if union == 0 {
		return 0
	}
	return float64(intersection) / float64(union)
}

func tokens(value string) map[string]struct{} {
	result := make(map[string]struct{})
	for _, token := range strings.Fields(value) {
		if len(token) > 1 || isNumeric(token) {
			result[token] = struct{}{}
		}
	}
	return result
}

func isNumeric(value string) bool {
	_, err := strconv.Atoi(value)
	return err == nil
}
