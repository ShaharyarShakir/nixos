# Media Hub: an offline "Netflix" desktop app

Project brief written 2026-11-24 after the media stack was deployed. Point an AI at
this file to start building. Nothing in the app itself exists yet; the *services* it
sits on top of are already running (see "Current system").

## 1. Goal (the owner's words, condensed)

One native desktop app, **not a browser tab**, where the owner can:

- **Watch** anime, TV shows and movies (Netflix-style browse, resume, next episode).
- **Request** any title from inside the app; it downloads automatically (torrents).
- **See what is happening**: what is downloaded, what is downloading, speed and ETA,
  how much of the disk the library uses, and whether each backend service is healthy.
- **Sync watch progress automatically** to MyAnimeList / AniList (anime) and to
  IMDb (movies/TV) if possible. Finishing an episode or movie must update the lists
  without any manual step.
- Stay **offline-friendly**: everything is downloaded locally and streamed from the
  local library. No streaming from the internet.

The owner explicitly dislikes: opening browser tabs, manual setup steps, apps that
need babysitting. Prefer automation over configuration screens.

## 2. Hard constraints

| Constraint | Value / rule |
|---|---|
| Machine | NixOS 26.05, laptop, 8 GB RAM (7.3 GiB usable), Intel UHD (VAAPI works), 8 threads |
| Disk | Root disk ~91% full, ~21 GB free. Media lives in a **20 GiB sparse ext4 image** at `/srv/media` (hard cap, by design) |
| Download size | 720p (480p fallback), roughly 150-540 MB per episode, up to ~1.2 GB per movie. x265 preferred. Never 1080p+ |
| Legality | Torrenting is legal in the owner's country (stated by the owner). Public trackers only |
| Deletion | Owner deletes watched things manually or lets Janitorr do it. Whole-season downloads are fine |
| Secrets | `/var/lib/media-stack/secrets.json` and `*.env` are root-only. An AI assistant must not read them; the app's daemon reads them as a dedicated service user |
| Privileged actions | Anything needing `sudo` (rebuilds, systemctl) is done by the owner in their own terminal. Give them the exact command |
| Browser | Do not build a web UI as the primary interface |

## 3. Current system (already deployed, verified working)

Declared in `/etc/nixos/modules/media-server.nix`, configured at boot by
`/etc/nixos/modules/media-server/provision.py` (idempotent, reruns daily and retries).

| Service | URL / port | Notes |
|---|---|---|
| Jellyfin | `http://localhost:8096` | Libraries: Movies, TV Shows, Anime under `/srv/media/library/{movies,tv,anime}`. VAAPI transcoding enabled |
| Seerr (request UI) | `http://localhost:5055` | Logs in through Jellyfin. Already linked to Sonarr and Radarr (profile "Small 720p"; anime goes to the `anime` root folder with series type anime) |
| Sonarr | `127.0.0.1:8989` `/api/v3` | TV + anime. Bound to localhost |
| Radarr | `127.0.0.1:7878` `/api/v3` | Movies. Bound to localhost |
| Prowlarr | `127.0.0.1:9696` `/api/v1` | Indexers: nyaasi, animetosho, tokyotosho, SubsPlease, yts, thepiratebay, limetorrents, Knaben. Anidex, eztv, torrentdownloads, uindex are Cloudflare-blocked or unreachable from the owner's network (retried daily) |
| qBittorrent | `127.0.0.1:8080` `/api/v2` | Localhost needs **no auth** (`LocalHostAuth=false`). Torrent port 51413 |
| Janitorr | docker container `docker-janitorr` | Disk-space-aware cleanup of old media. Config written by provision.py to `/var/lib/janitorr/config/application.yml` |

Facts learned the hard way (do not rediscover):

- Sonarr/Radarr **reject** a qBittorrent that deletes torrents itself. qBittorrent is set
  to *Stop* at ratio 1 or 60 min; Sonarr/Radarr then remove the torrent and its download
  copy. Library files are **hardlinks** into `/srv/media/library` (needs downloads and
  library on the same filesystem, which is why everything is inside `/srv/media`).
- `Meta\MigrationVersion=8` must stay in the qBittorrent config or its migration resets
  the share-limit action on every start.
- Arr API keys: one shared key, set through `SONARR__AUTH__APIKEY` etc. env files. Auth
  method is `External` + `DisabledForLocalAddresses`.
- Seerr: after setup an extra `/auth/jellyfin` login must **not** send hostname fields
  (error "Jellyfin hostname already configured"). Check `settings/public.mediaServerType`
  (4 = not configured).
- Prowlarr validates indexers on add and rejects unreachable ones, so provisioning retries.
- A systemd ordering deadlock happened once (`media-provision` waiting on
  `docker-janitorr` which was ordered after it). Do not add `After=media-provision`.
- Janitorr container runs as root (`--user=0:0`) because its config is mode 0600.
- Jellyfin admin = user `shaharyar`; password is in `/var/lib/media-stack/credentials.txt`
  (owner reads it; assistants must not).
- Desktop apps already installed: **Zenith** (`pkgs` wrapper in `packages/zenith.nix`,
  v0.2.17, third-party, 1-star, unaudited; launches and shows its login screen),
  **Jellyfin Desktop** (mpv based), **VLC 3.0.24**.

Open items at time of writing: the Janitorr container needed one more
`sudo nixos-rebuild switch --flake /etc/nixos#nixos` to apply a permissions fix;
a House of the Dragon S01 season pack was requested in Seerr and was still fetching
torrent metadata (no seeds connected yet).

## 4. What already exists (and why the owner still wants more)

- **Zenith**: native app for Jellyfin playback + Seerr requests. Covers watch + request.
  Missing: service monitoring, disk/queue/ETA view, list sync.
- **Homepage / Homarr**: dashboards for service health, queues, disk. Browser based, no
  watching or requesting.
- **Trakt plugin for Jellyfin** (`jellyfin/jellyfin-plugin-trakt`, official, maintained)
  scrobbles movies/TV to Trakt automatically. Cheapest route for non-anime sync.
- **MAL-Sync** (browser extension, see section 7) does the anime list sync but only in a
  browser; it has a Jellyfin page integration. The app should reproduce its *behaviour*,
  not run in a browser.

Nothing found combines watch + request + monitor + list sync in one native window. That
gap is the project.

## 5. Product requirements (screens)

1. **Home**: continue watching, next up, recently added, "downloading now" strip.
2. **Library**: Movies / TV / Anime tabs, filters (unwatched, in progress), search,
   title page (seasons, episodes, watched marks, resume).
3. **Discover + Request**: search and trending (from Seerr), one-click request. For TV,
   choose whole season or from episode N onward (set monitoring in Sonarr). Show request
   status (requested, searching, downloading, available).
4. **Downloads**: live queue from qBittorrent + Sonarr/Radarr: title, progress, speed,
   **ETA**, seeds/peers, stalled warnings, pause/remove.
5. **Storage**: used / free of the 20 GiB media disk, breakdown by movies/TV/anime/
   downloads, biggest items, "what Janitorr will delete next", delete button.
6. **Services**: health tiles for Jellyfin, Seerr, Sonarr, Radarr, Prowlarr, qBittorrent,
   Janitorr, indexer status, last `media-provision` result.
7. **Player**: playback with resume and next-episode; position reported back so progress
   and list sync work (see sections 6 and 7).
8. **Settings**: connect/disconnect MAL, AniList, Trakt; sync toggles; nothing about
   service plumbing (that is NixOS's job).

## 6. Proposed architecture

```
 desktop shell (Tauri 2 + TypeScript/React)         native window, no browser
        |  local HTTP/JSON (127.0.0.1) or Tauri commands
 media-hub daemon (Go, systemd service, own user)   holds secrets, aggregates APIs
        |-- Jellyfin API   (library, users, playback state, sessions)
        |-- Seerr API      (search, discover, requests)
        |-- Sonarr/Radarr  (queue, monitoring, history, delete)
        |-- qBittorrent    (speeds, ETA, peers)
        |-- Prowlarr       (indexer health)
        |-- disk stats     (statfs on /srv/media)
        `-- tracker sync   (MAL, AniList, Trakt) with a local SQLite outbox
```

- Why a daemon: the shell should never hold API keys; the daemon can run the sync even
  when the window is closed, and it is testable without a GUI. Go matches the owner's
  earlier work in this repo (the deleted `goxdcc-manager`).
- Deploy as a NixOS module next to `media-server.nix`; secrets via the same
  `/var/lib/media-stack` files (add a group-readable copy for the daemon user only).
- Keep it small: this is an aggregator, not another media manager. Do not reimplement
  Sonarr/Radarr logic.

### Playback (biggest technical risk)

Options, in order of preference:
1. **Hand off to an external player** (mpv or VLC) with a Jellyfin stream/file URL, and
   report progress from the daemon by polling Jellyfin `Sessions` / `UserData`.
   Lowest risk, matches the owner's wish to use VLC. Build this first.
2. **Embed libmpv** in the Tauri window for a true single-window experience. More work;
   needs verification on this machine (Wayland, VAAPI).
3. HTML5 `<video>` in the webview: avoid. WebKitGTK needs GStreamer plugins for HEVC
   (Zenith's README says the same) and x265 files will fail or force transcoding.

## 7. List sync design

Trigger: the daemon watches Jellyfin playback state. When an episode or movie crosses a
"watched" threshold (Jellyfin marks played at ~90%, use `UserData.Played`), push progress.

**Anime -> MyAnimeList and AniList (primary).**
- MyAnimeList official API v2 with OAuth2 PKCE: update `my_list_status` (episodes
  watched, status, score). AniList: GraphQL `SaveMediaListEntry`. (Written from memory of
  the public docs; verify at implementation time.)
- Identify the show: map Jellyfin item -> MAL/AniList id (title matching + TVDB/AniDB
  ids from Sonarr, season/episode offset handling, specials). This mapping is the hard
  part; MAL-Sync solves it, copy its approach.
- **Reuse the owner's earlier code**: `goxdcc-manager/backend/internal/anime/mal.go`
  (471 lines, MAL OAuth + list update) and `matcher.go` (Jellyfin series identification
  using Shoko metadata) exist in git history:
  `git show 98857c9:goxdcc-manager/backend/internal/anime/mal.go` and
  `git show 4a883a1:goxdcc-manager/backend/internal/anime/matcher.go`
  (commits from 2026-11-19; the folder was later deleted from the working tree).
- Also consider Simkl and Kitsu later; MAL-Sync supports both.

**Movies and TV -> IMDb: not possible officially.** IMDb has no public write API (its
data API is paid and read-only). Realistic options:
- **Trakt** (`/scrobble/start|pause|stop`, `/sync/history`): free API, accepts IMDb ids.
  Use this as the "IMDb-equivalent". Offer an IMDb CSV export of the watch history
  so the owner can import it into IMDb manually if they want.
- Browser automation of imdb.com: fragile and against their terms; do not build it
  without asking the owner first.
- Option: install the official Jellyfin Trakt plugin for movies/TV and write custom sync
  only for anime.

### MAL-Sync as the reference implementation

Repo: https://github.com/MALSync/MALSync , **GPL-3.0**, TypeScript, active (pushed
2026-11-23), ~3k stars. Useful parts (paths under `src/`):

- `_provider/{MyAnimeList_api, AniList, Kitsu, Simkl, Shikimori, Local}/` plus
  `singleAbstract.ts`, `listAbstract.ts`, `singleFactory.ts`: one abstraction over several
  trackers (get/set status, episode, score). Copy this design.
- `_provider/liveSyncCheck.ts`, `helper.ts`: sync logic and edge cases.
- `pages/` (97 entries, includes a Jellyfin integration): per-site detection of
  title / episode / watched state, i.e. how it knows what the user is watching.
- `pageInterface.ts`: the contract each page adapter implements.

**Licence warning:** GPL-3.0 means copying its code makes this project GPL-3.0 too.
Reading it for ideas is fine. Decide with the owner before copying code.

## 8. API cheat sheet

Verified against running instances during setup (Sonarr 4.0.20, Radarr 6.4.4, Prowlarr
2.6.5, Jellyfin 10.11.11, Seerr 3.2.0, qBittorrent 5.2.2):

- Sonarr/Radarr (`/api/v3`, header `X-Api-Key`): `system/status`, `rootfolder`,
  `qualityprofile`, `qualitydefinition`, `customformat`, `downloadclient`, `queue`,
  `movie/lookup?term=tmdb:ID`, `movie`, `release?movieId=`, `command`
  (`MissingEpisodeSearch`, `MissingMoviesSearch`).
- Prowlarr (`/api/v1`): `indexer`, `indexer/schema`, `applications`, `command`.
- qBittorrent (`/api/v2`, no auth from localhost): `torrents/info` (state, progress,
  dlspeed, eta, num_seeds), `transfer/info`, `app/preferences`.
- Jellyfin: `System/Info/Public`, `Users/AuthenticateByName` (header
  `Authorization: MediaBrowser Client=..., Device=..., DeviceId=..., Version=...`),
  `Library/VirtualFolders`, `Auth/Keys`.
- Seerr (`/api/v1`, session cookie from `POST /auth/jellyfin`, or `X-Api-Key`):
  `status`, `settings/public`, `settings/main` (apiKey), `settings/jellyfin/library`,
  `settings/{radarr,sonarr}`. Seerr publishes an OpenAPI spec at `/api-docs`; check it for
  `search`, `discover`, `request`, `media`. Not yet exercised here.
- Not yet verified: Jellyfin `Sessions`, `Items`, `UserData`, `PlayedItems`; read the
  Jellyfin OpenAPI at `/api-docs/swagger` on the running server.

## 9. Phased plan and time estimates

Estimates assume an AI writes the code and the owner reviews and tests. They are rough.

| Phase | Scope | Rough time |
|---|---|---|
| 0 | Finish the stack: apply the Janitorr fix, confirm the HOTD download imports, play it in VLC | 1 hour |
| 1 | Daemon + status/downloads/storage/services screens (read-only, no sync) | 1-2 days |
| 2 | Request screen via Seerr, "from episode N" monitoring, request status | 1 day |
| 3 | Library + hand-off playback to mpv/VLC, resume, next episode | 1-2 days |
| 4 | Tracker sync: MAL + AniList for anime (reuse old `mal.go`), Trakt for movies/TV, IMDb CSV export | 2-4 days |
| 5 | Polish: artwork, continue watching, embedded libmpv player, packaging as a NixOS module | 1-3 weeks |

A first usable version (phases 1-3) is roughly 3-5 working days. A polished Netflix-like
result is 2-4 weeks, most of it the player and the anime id mapping.

## 10. Rules for the AI building this

- **Plan before building; show each change and wait for approval** on anything that
  touches the running system. The owner has asked for this repeatedly.
- Never read `/var/lib/media-stack/*` secrets. Build the daemon so it reads them itself.
- Anything needing `sudo` (rebuild, systemctl) is run by the owner; give the exact
  command. `nixos-rebuild` cannot be run by the assistant (no tty for the password).
- Test against **throwaway instances** the way setup was tested: run the real Sonarr,
  Radarr, Jellyfin, Seerr, qBittorrent binaries from the Nix store on high ports with temp
  data dirs, then delete them. Do not experiment on the live services.
- Verify claims before reporting them. Where this file says "from memory" or "not yet
  verified", check the live API or docs first.
- Keep the disk in mind: ~21 GB free on root. Do not add large dependencies casually;
  clean up build artefacts and test downloads.
- Use only Nix-managed tooling; add the app as a module in `/etc/nixos/modules/` and
  list it in `flake.nix`, same as `media-server.nix`. The tree is a git repo with many
  uncommitted changes; do not commit unless asked.
- Prefer small, working increments the owner can try after each phase.

## 11. Open questions for the owner

1. Daemon language: Go (matches earlier work) or Rust (matches Tauri)?
2. Playback: is hand-off to an external VLC/mpv window acceptable for the first
   versions, or must it be inside the app window from day one?
3. Trackers: MAL only, or also AniList / Kitsu / Simkl? Is Trakt acceptable in place of
   IMDb (which has no write API)?
4. Copy MAL-Sync code (project becomes GPL-3.0) or only take design ideas?
5. Keep Zenith as the daily app until phase 3 lands?
