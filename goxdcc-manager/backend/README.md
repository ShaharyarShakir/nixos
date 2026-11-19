# XDCC Manager backend

Go HTTP server for the XDCC Manager frontend. It exposes read-only views of local `go-xdcc` state and implements Phase 3 Jellyfin → MyAnimeList watch-progress synchronisation with persistent SQLite state.

## Design

- Standard library HTTP server; `gopkg.in/yaml.v3` for go-xdcc config and `modernc.org/sqlite` (pure Go) for anime state.
- Production React assets are embedded with `go:embed` from `web/dist`; the same process serves the API and the SPA. Unknown API paths still return JSON `404`, while browser routes fall back to `index.html`.
- Structured JSON logs to stdout via `log/slog`. Secrets are never logged.
- `context.Context` is threaded through all readers and writers.
- A configurable per-request timeout is applied by middleware.
- SIGINT and SIGTERM trigger graceful HTTP shutdown and worker cancellation.
- Every success response uses:

  ```json
  { "data": { "...": "..." }, "meta": { "generatedAt": "...", "apiVersion": "v1" } }
  ```

- Every error response uses:

  ```json
  { "error": { "code": "invalid_query", "message": "..." } }
  ```

- Unknown paths return `404`; unsupported methods return `405`.

### Packages

| Package | Responsibility |
| --- | --- |
| `cmd/server` | Startup, config load, SQLite/service wiring, signal handling, graceful shutdown |
| `internal/appconfig` | Environment parsing and localhost/CORS/path validation |
| `internal/api` | Routing, middleware, JSON envelopes and errors |
| `internal/goxdcc` | Config parsing and secret redaction reporting |
| `internal/trackers` | Tracker directory listing and validated single-file reads |
| `internal/downloads` | Read-only recursive download file scan |
| `internal/service` | Fixed `systemctl show go-xdcc.service` query |
| `internal/logs` | Fixed `journalctl` query with validated line/time options |
| `internal/bots` | Read-only `bots.json` cache parsing |
| `internal/anime` | MAL OAuth/client, Jellyfin webhook parsing, Shoko identification, matching, sync engine, encrypted token/SQLite store |

## Environment variables

### Server and Phase 2 paths

| Variable | Default | Notes |
| --- | --- | --- |
| `XDCC_MANAGER_ADDR` | — | Full `host:port`. Host must be `127.0.0.1`. Overrides `PORT`. |
| `XDCC_MANAGER_PORT` | `8080` | Used when `ADDR` is unset. Range 1–65535. The NixOS module sets `ADDR=127.0.0.1:8787`. |
| `XDCC_MANAGER_CORS_ORIGINS` | `http://127.0.0.1:5173` | Comma-separated local HTTP origins with explicit ports. First origin receives the OAuth callback redirect; the NixOS module sets it to `http://127.0.0.1:8787`. |
| `XDCC_MANAGER_CONFIG_PATH` | `/var/lib/goxdcc/config/config.yaml` | Absolute path. |
| `XDCC_MANAGER_TRACKERS_DIR` | `/var/lib/goxdcc/config/trackers` | Absolute path. |
| `XDCC_MANAGER_DOWNLOADS_DIR` | `/srv/media/downloads/complete/xdcc` | Absolute path. |
| `XDCC_MANAGER_BOTS_PATH` | `/var/lib/goxdcc/data/bots.json` | Absolute path. |
| `XDCC_MANAGER_REQUEST_TIMEOUT` | `10s` | Positive Go duration. |
| `XDCC_MANAGER_LOG_LINES_MAX` | `500` | Upper bound for `lines`; range 1–5000. |

### Phase 3 state and credentials

| Variable | Default | Notes |
| --- | --- | --- |
| `XDCC_MANAGER_DB_PATH` | `/var/lib/goxdcc-manager/anime.db` | Absolute SQLite state path. |
| `XDCC_MANAGER_TOKEN_KEY_PATH` | `/var/lib/goxdcc-manager/token.key` | Absolute path for a generated `0600` token encryption key. |
| `XDCC_MANAGER_TOKEN_ENCRYPTION_KEY` | — | Base64 of exactly 32 bytes; overrides the key file. Generate with `openssl rand -base64 32`. |
| `XDCC_MANAGER_MAL_CLIENT_ID` | — | MAL OAuth app client ID; must be set with the secret. |
| `XDCC_MANAGER_MAL_CLIENT_SECRET` | — | MAL OAuth app client secret; must be set with the ID. |
| `XDCC_MANAGER_MAL_REDIRECT_URI` | `http://<listen>/api/anime/mal/callback` | Must be a local HTTP URL with that exact path. |
| `XDCC_MANAGER_JELLYFIN_URL` | `http://127.0.0.1:8096` | Local HTTP origin with a port. |
| `XDCC_MANAGER_JELLYFIN_API_KEY` | — | Optional; enables richer Jellyfin metadata reads. |
| `XDCC_MANAGER_JELLYFIN_USER_ID` | — | Optional filter for webhook events. |
| `XDCC_MANAGER_JELLYFIN_SERVER_ID` | — | Optional validation of webhook server ID. |
| `XDCC_MANAGER_JELLYFIN_WEBHOOK_SECRET` | — | Shared secret sent in `X-Goxdcc-Webhook-Token`. Required to accept webhooks. |
| `XDCC_MANAGER_SHOKO_URL` | `http://127.0.0.1:8111` | Local HTTP origin; `/api/v3` is appended internally. |
| `XDCC_MANAGER_SHOKO_API_KEY` | — | Optional; enables Shoko-assisted identification. |
| `XDCC_MANAGER_SYNC_ENABLED` | `true` | Master auto-sync switch; editable in the UI. |
| `XDCC_MANAGER_PLAYBACK_THRESHOLD` | `0.85` | Completion fraction, 0.5–1. |
| `XDCC_MANAGER_HANDLE_SPECIALS` | `false` | Global specials/OVA switch; the mapping must also allow them. |
| `XDCC_MANAGER_MIN_MATCH_CONFIDENCE` | `0.85` | Minimum identification score, 0.5–1. |
| `XDCC_MANAGER_WEBHOOK_MAX_AGE` | `10m` | Accepted event age, 1m–24h. |

Invalid configuration fails startup with exit code 2 and a structured log line. The server also refuses to start when `os.Geteuid()` is `0`.

Example with a separate port and explicit state paths:

```sh
XDCC_MANAGER_PORT=18081 \
XDCC_MANAGER_CORS_ORIGINS=http://127.0.0.1:5173 \
XDCC_MANAGER_DB_PATH=/tmp/opencode/xdcc-anime.db \
XDCC_MANAGER_TOKEN_KEY_PATH=/tmp/opencode/xdcc-token.key \
nix shell nixpkgs#go --command go run ./cmd/server
```

## Endpoints

### Phase 2 read-only API

| Method | Path | Description |
| --- | --- | --- |
| `GET` | `/api/health` | Liveness and API mode |
| `GET` | `/api/service/status` | systemd state for `go-xdcc.service` |
| `GET` | `/api/logs` | Recent journal entries |
| `GET` | `/api/config` | Redacted go-xdcc configuration values |
| `GET` | `/api/trackers` | Active tracker files in the tracker directory |
| `GET` | `/api/trackers/{name}` | Raw YAML and parsed fields for one tracker |
| `GET` | `/api/downloads` | Read-only file scan of the download directory |
| `GET` | `/api/bots` | Cached NIBL bot records from `bots.json` |

### Phase 3 anime tracking API

| Method | Path | Description |
| --- | --- | --- |
| `GET` | `/api/anime/status` | MAL connection and queue summary; no secrets |
| `GET`, `POST` | `/api/anime/mal/auth/start` | Start OAuth. `GET` redirects the browser to MAL; `POST` returns JSON. |
| `GET` | `/api/anime/mal/callback` | Validate PKCE/state and exchange the authorization code |
| `POST` | `/api/anime/mal/disconnect` | Clear stored tokens and cached list state |
| `POST` | `/api/anime/mal/import` | Import/refresh the authenticated user's MAL list |
| `GET` | `/api/anime/library` | Search cached MAL entries by title/status |
| `GET` | `/api/anime/jellyfin/series` | Series observed in webhook events |
| `GET` | `/api/anime/mappings/suggestions` | Identification candidates for a Jellyfin series |
| `GET`, `PUT` | `/api/anime/mappings` | List or create/correct a Jellyfin → MAL mapping |
| `DELETE` | `/api/anime/mappings/{id}` | Remove a mapping |
| `GET` | `/api/anime/activity` | Persistent sync history (`limit` 1–500, optional `result`) |
| `POST` | `/api/anime/activity/{id}/retry` | Requeue a retryable failed event |
| `GET`, `PUT` | `/api/anime/settings` | Read/update non-secret sync settings |
| `POST` | `/api/anime/sync/manual` | Re-evaluate one watched episode |
| `POST` | `/api/anime/jellyfin/webhook` | Authenticated Jellyfin playback webhook receiver |

OAuth state is hashed and stored server-side, then duplicated in an HttpOnly SameSite=Lax cookie scoped to `/api/anime/mal/callback`. MAL callbacks redirect to the first configured CORS origin at `/anime/connection?mal=connected` or `?mal=error&reason=...`.

Webhook requests require `Content-Type: application/json`, a loopback remote address, and an exact `X-Goxdcc-Webhook-Token` header. See [../docs/jellyfin-webhook.md](../docs/jellyfin-webhook.md).

### Embedded frontend

The Nix package builds the Vite output and copies it into `backend/web/dist` before compiling. `internal/api/static.go` serves files from that embedded filesystem on the same origin as the API:

- `GET /` and browser routes such as `GET /anime/connection` return `index.html`.
- Hashed files under `/assets/` are served with immutable cache headers and are excluded from request logging.
- `GET /api/...` paths that are not registered still return the JSON `not_found` envelope.

When running from source without the embedded build, `go build ./...` still works: `web/dist/index.html` is a checked-in placeholder.

### Logs query parameters

- `lines`: integer 1–`XDCC_MANAGER_LOG_LINES_MAX`; default `100`.
- `since`: RFC3339 timestamp, or a relative value such as `15m`, `2h`, `1d`; maximum 30 days.

### Error codes

Examples include `invalid_query`, `invalid_body`, `invalid_id`, `invalid_tracker`, `tracker_not_found`, `method_not_allowed`, `origin_not_allowed`, `service_status_unavailable`, `journal_unavailable`, `journal_permission_denied`, `config_unavailable`, `mal_not_configured`, `mal_disconnected`, `mal_rate_limited`, `webhook_unauthorized`, `webhook_not_local`, `invalid_webhook`, and `internal_error`.

## State and synchronisation

SQLite stores: MAL library entries, Jellyfin series observations, mappings, webhook events, sync activity/history, settings, and OAuth state. MAL access/refresh tokens are encrypted with AES-256-GCM before storage.

Sync safeguards:

- Only `PlaybackStart`, `PlaybackProgress`, and `PlaybackStop` are accepted.
- Progress updates require completion/threshold evidence; partial plays are skipped.
- Events are deduplicated by a stable event ID; replayed episodes cannot double count.
- Watched counts are monotonic: MAL progress is only advanced, never reduced.
- `Completed` is set only when the total episode count is known.
- Specials/OVAs require both the global setting and a mapping that includes specials.
- Matches below the minimum confidence are skipped until manually corrected.
- Retryable failures remain in the queue with a diagnostic reason in activity history.

Jellyfin provides series/season/episode identifiers and playback state. Shoko is optional and supplies MAL IDs plus AniDB episode types (`Episode`, `Special`, `Trailer`, `Credits`, `Parody`) for safer identification. There is no direct Shoko absolute-episode-to-MAL mapping; ambiguous cases must be corrected manually.

## systemd and journal access

The only systemd unit queried is the constant `go-xdcc.service`. There is no HTTP parameter for unit names.

```text
systemctl show go-xdcc.service --property=... --no-pager
journalctl -u go-xdcc.service -n <lines> --no-pager --output=json ...
```

Both commands use `exec.CommandContext` with fixed argument lists. No shell is involved.

## Minimum permissions

The backend process needs:

- Read and execute permission on parent directories of Phase 2 config/tracker/download/bot paths.
- Read permission for `config.yaml`, tracker `.yaml` files, and `bots.json` where those views are used.
- Read and execute permission on the download root and its subdirectories for metadata scanning.
- Write permission on the directory containing `XDCC_MANAGER_DB_PATH` and `XDCC_MANAGER_TOKEN_KEY_PATH`.
- Journal access via `systemd-journal` membership or equivalent ACLs for logs.

The hardened NixOS unit intentionally grants only write access to `/var/lib/xdcc-manager`; it does not grant media or go-xdcc state access, so the Phase 2 read-only views can be unavailable in that deployment. See [../docs/deployment.md](../docs/deployment.md).

Do not run the backend as root.

## Startup and validation

```sh
cd /etc/nixos/goxdcc-manager/backend
nix shell nixpkgs#go --command go build ./...
nix shell nixpkgs#go --command go vet ./...
nix shell nixpkgs#go --command go run ./cmd/server
```

Manual smoke checks:

```sh
curl -s http://127.0.0.1:8080/api/health
curl -s http://127.0.0.1:8080/api/anime/status
curl -s http://127.0.0.1:8080/api/anime/settings
```

Under the NixOS service use port `8787` and the embedded UI:

```sh
curl -fsS http://127.0.0.1:8787/api/health
curl -s -o /dev/null -w '%{http_code}\n' http://127.0.0.1:8787/
```

No automated tests or test dependencies are included. Do not run `go test`.

## Limitations

- MAL → Jellyfin synchronisation is not implemented.
- Jellyfin Webhook plugin installation/configuration is a manual host step.
- Shoko is optional; without it, identification relies on Jellyfin provider IDs, titles, and the cached MAL list.
- Configuration endpoints return connection booleans only; values of keys/tokens are never returned.
- Download scanning reports filesystem metadata only; it does not infer active transfers, speeds, ETAs, or CRC state.
- Tracker files are read as-is; malformed or non-regular files are ignored in the list endpoint.
