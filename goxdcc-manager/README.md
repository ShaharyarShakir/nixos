# XDCC Manager — Phase 4

XDCC Manager is a localhost-only React frontend plus a small Go backend. Phase 2 exposed read-only views of the running `go-xdcc` service. Phase 3 adds Jellyfin → XDCC Manager → MyAnimeList watch-progress synchronisation, with optional Shoko-assisted identification, persistent sync state, and a dedicated Anime Tracking section. Phase 4 packages the app as a single Go binary with the React build embedded and deploys it as a native NixOS systemd service.

This project does **not** start, stop, or modify `go-xdcc`; edit config/tracker/download files, media, systemd units, NixOS configuration, or containers. The only writes are to the backend's own SQLite state file and to the authenticated user's MAL list when an episode is confidently identified.

## Layout

```text
goxdcc-manager/
├── backend/   # Go API server, SQLite state, MAL/Jellyfin/Shoko clients
├── client/    # React + Vite frontend
└── docs/      # Jellyfin Webhook plugin setup and template
```

See [backend/README.md](backend/README.md) for environment variables, endpoints, and startup; [client/README.md](client/README.md) for frontend usage; [docs/deployment.md](docs/deployment.md) for the NixOS service, secrets and operations; and [docs/jellyfin-webhook.md](docs/jellyfin-webhook.md) for the manual Jellyfin plugin configuration.

## Quick start

Terminal 1 — backend (must be run as a non-root user):

```sh
cd /etc/nixos/goxdcc-manager/backend
nix shell nixpkgs#go --command go run ./cmd/server
```

Terminal 2 — frontend:

```sh
cd /etc/nixos/goxdcc-manager/client
nix shell nixpkgs#nodejs_22 nixpkgs#pnpm --command pnpm install --frozen-lockfile
nix shell nixpkgs#nodejs_22 nixpkgs#pnpm --command pnpm dev
```

Open <http://127.0.0.1:5173>. The header connection indicator shows whether the live backend is reachable.

To run the UI with simulated data instead of the backend:

```sh
cd /etc/nixos/goxdcc-manager/client
VITE_DATA_MODE=mock nix shell nixpkgs#nodejs_22 nixpkgs#pnpm --command pnpm dev
```

Mock mode is explicit only. A failed live request never silently falls back to mock data.

## Production (NixOS service)

The Nix package in `/etc/nixos/packages/xdcc-manager.nix` builds the frontend with pnpm, copies `client/dist` into `backend/web/dist`, and compiles the Go backend with the assets embedded via `go:embed`. No Node.js, pnpm, or dependency download happens at runtime.

The module `/etc/nixos/modules/xdcc-manager.nix` runs the binary as `xdcc-manager:xdcc-manager` on `127.0.0.1:8787` with state in `/var/lib/xdcc-manager`. It is registered in the flake but disabled by default. Production UI and API share one origin:

```text
http://127.0.0.1:8787
```

See [docs/deployment.md](docs/deployment.md) for enabling the module, creating `/etc/xdcc-manager/secrets`, and the operational commands.

## Phase 3 configuration

Set these in the backend process environment before first launch. Full details are in the backend README.

```sh
export XDCC_MANAGER_MAL_CLIENT_ID='<MAL app client id>'
export XDCC_MANAGER_MAL_CLIENT_SECRET='<MAL app client secret>'
export XDCC_MANAGER_TOKEN_ENCRYPTION_KEY="$(openssl rand -base64 32)"
export XDCC_MANAGER_JELLYFIN_API_KEY='<Jellyfin api key>'
export XDCC_MANAGER_JELLYFIN_USER_ID='<Jellyfin user id>'
export XDCC_MANAGER_JELLYFIN_WEBHOOK_SECRET="$(openssl rand -hex 32)"
export XDCC_MANAGER_SHOKO_API_KEY='<Shoko api key>'
```

MAL OAuth credentials are registered in the MAL developer portal with callback `http://127.0.0.1:8787/api/anime/mal/callback`. Tokens are encrypted at rest with the 32-byte key above (or a generated `0600` key file) and are never returned to the browser or written to logs.

The Webhook plugin still needs to be installed manually in Jellyfin and pointed at `http://127.0.0.1:8787/api/anime/jellyfin/webhook` with the shared secret header. See [docs/jellyfin-webhook.md](docs/jellyfin-webhook.md).

## What is live and what is mock

Live, backend-backed:

- Dashboard service state, tracker totals, download scan summary, config values, and recent journal lines
- Trackers, downloads, logs, bots, and settings read-only views
- Series detail tracker/download tabs
- All Anime Tracking screens: MAL connection, cached library, mappings, sync activity, and settings

Mock-only (clearly labeled in the UI):

- Series list metadata, posters, overview, seasons, and coverage
- Series detail metadata and activity tab
- History timeline, NIBL search simulation, general preferences
- Anime Tracking data and actions when `VITE_DATA_MODE=mock` is set explicitly

## Validation

No automated tests or test frameworks are included. Verify with build, static analysis, and manual checks:

```sh
cd /etc/nixos/goxdcc-manager/backend
nix shell nixpkgs#go --command go build ./...
nix shell nixpkgs#go --command go vet ./...
```

```sh
cd /etc/nixos/goxdcc-manager/client
nix shell nixpkgs#nodejs_22 nixpkgs#pnpm --command pnpm typecheck
nix shell nixpkgs#nodejs_22 nixpkgs#pnpm --command pnpm build
```

Nix package and system build (no activation):

```sh
cd /etc/nixos
nix build .#xdcc-manager
nixos-rebuild build --flake /etc/nixos#nixos
```

## Security boundaries

- The HTTP server binds only `127.0.0.1` and refuses non-loopback addresses; the process refuses to run as root.
- CORS allows only explicit local HTTP origins. No wildcard CORS.
- MAL OAuth uses PKCE plus a server-side hashed `state` counterchecked against an HttpOnly SameSite=Lax callback cookie.
- Webhook requests require a constant-time shared-secret header and a loopback remote address.
- Configuration endpoints return only connection booleans for MAL/Jellyfin/Shoko secrets; frontend responses and logs contain no tokens or API keys.
- SQLite storage is outside the frontend. A manual launch defaults to `/var/lib/goxdcc-manager/anime.db` and `/var/lib/goxdcc-manager/token.key`; the NixOS service uses `/var/lib/xdcc-manager/anime.db` and `/var/lib/xdcc-manager/token.key` with `0600` permissions.
- Phase 2 read-only commands remain fixed-argument `systemctl show go-xdcc.service` and `journalctl -u go-xdcc.service` queries.
- The production unit has no media/go-xdcc state access; see [docs/deployment.md](docs/deployment.md).

## Out of scope

MAL → Jellyfin synchronisation is not implemented. go-xdcc, Jellyfin, Shoko, qBittorrent, media files, and firewall defaults are not modified by this project. Activating the service is a manual host step.
