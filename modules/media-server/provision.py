"""Idempotent first-boot and every-boot provisioning for the media stack.

Reads a JSON config (hosts, paths, size limits) and a JSON secrets file, then
makes Prowlarr, Sonarr, Radarr, Jellyfin, Seerr and Janitorr agree with the
declared setup.  Safe to re-run: every step looks up existing objects first.
Only the Python standard library is used.
"""

import json
import os
import sys
import http.cookiejar
import time
import urllib.error
import urllib.parse
import urllib.request


def log(msg):
    print(f"[media-provision] {msg}", flush=True)


def call(method, url, key=None, body=None, headers=None, retries=0, quiet=False, opener=None):
    hdrs = {"Content-Type": "application/json", "Accept": "application/json"}
    if key:
        hdrs["X-Api-Key"] = key
    if headers:
        hdrs.update(headers)
    data = None if body is None else json.dumps(body).encode()
    last = None
    for attempt in range(retries + 1):
        req = urllib.request.Request(url, method=method, headers=hdrs, data=data)
        try:
            with (opener.open if opener else urllib.request.urlopen)(req, timeout=120) as resp:
                text = resp.read().decode()
                if not text:
                    return None
                try:
                    return json.loads(text)
                except ValueError:
                    return text
        except urllib.error.HTTPError as err:
            detail = err.read().decode()[:500]
            last = RuntimeError(f"{method} {url} -> HTTP {err.code}: {detail}")
            if err.code < 500 or attempt == retries:
                break
        except (urllib.error.URLError, OSError) as err:
            last = RuntimeError(f"{method} {url} -> {err}")
        time.sleep(3)
    if not quiet:
        log(str(last))
    raise last


def wait_for(name, url, key=None, timeout=300):
    deadline = time.time() + timeout
    while time.time() < deadline:
        try:
            call("GET", url, key, quiet=True)
            log(f"{name} is up")
            return
        except RuntimeError:
            time.sleep(3)
    raise SystemExit(f"{name} did not come up at {url} within {timeout}s")


def field_values(fields, **values):
    """Set named fields on a *arr schema 'fields' list."""
    for field in fields:
        if field["name"] in values:
            field["value"] = values[field["name"]]
    return fields


# --------------------------------------------------------------------------
# Sonarr / Radarr
# --------------------------------------------------------------------------
X265_REGEX = r"(?i)(^|[^a-z0-9])((x|h)[ ._-]?265|hevc)([^a-z0-9]|$)"


def provision_arr(app, cfg, secrets):
    """Configure one of sonarr/radarr (identical API, v3)."""
    base = cfg["hosts"][app] + "/api/v3"
    key = secrets["arr_api_key"]
    is_tv = app == "sonarr"
    limits = cfg["limits"]["series" if is_tv else "movies"]
    wait_for(app, base + "/system/status", key)

    # Root folders
    have = {r["path"] for r in call("GET", base + "/rootfolder", key)}
    for path in cfg["root_folders"][app]:
        if path not in have:
            call("POST", base + "/rootfolder", key, {"path": path})
            log(f"{app}: root folder {path}")

    # Download client: qBittorrent on localhost, no auth (localhost whitelist)
    clients = call("GET", base + "/downloadclient", key)
    if not any(c["implementation"] == "QBittorrent" for c in clients):
        schema = next(
            c
            for c in call("GET", base + "/downloadclient/schema", key)
            if c["implementation"] == "QBittorrent"
        )
        category = "tv-sonarr" if is_tv else "radarr"
        cat_field = "tvCategory" if is_tv else "movieCategory"
        schema["name"] = "qBittorrent"
        schema["enable"] = True
        schema["removeCompletedDownloads"] = True
        schema["removeFailedDownloads"] = True
        field_values(
            schema["fields"],
            host="127.0.0.1",
            port=cfg["ports"]["qbittorrent"],
            useSsl=False,
            **{cat_field: category},
        )
        call("POST", base + "/downloadclient?forceSave=true", key, schema)
        log(f"{app}: qBittorrent download client")

    # Media management: hardlinks, unmonitor on delete, free space guard
    mm = call("GET", base + "/config/mediamanagement", key)
    mm["copyUsingHardlinks"] = True
    mm["deleteEmptyFolders"] = True
    mm["minimumFreeSpaceWhenImporting"] = cfg["limits"]["min_free_import_mb"]
    mm["recycleBin"] = ""
    mm["downloadPropersAndRepacks"] = "doNotPrefer"
    mm["autoUnmonitorPreviouslyDownloadedEpisodes" if is_tv else "autoUnmonitorPreviouslyDownloadedMovies"] = True
    call("PUT", base + "/config/mediamanagement/" + str(mm["id"]), key, mm)

    # Size limits (MB per minute of runtime)
    defs = call("GET", base + "/qualitydefinition", key)
    for d in defs:
        name = d["quality"]["name"]
        if "480p" in name or name in ("SDTV", "DVD"):
            tier = limits["sd"]
        elif "720p" in name:
            tier = limits["hd720"]
        elif "1080p" in name:
            tier = limits["hd1080"]
        else:
            tier = {"min": 0, "preferred": 1, "max": 1}
        d["minSize"] = tier["min"]
        d["preferredSize"] = tier["preferred"]
        d["maxSize"] = tier["max"]
    call("PUT", base + "/qualitydefinition/update", key, defs)

    # Custom format: prefer x265/HEVC (same quality, a third of the bytes)
    cfs = {c["name"]: c for c in call("GET", base + "/customformat", key)}
    if "x265" not in cfs:
        spec_schema = next(
            c
            for c in call("GET", base + "/customformat/schema", key)
            if c["implementation"] == "ReleaseTitleSpecification"
        )
        spec = {
            "name": "x265/HEVC",
            "implementation": "ReleaseTitleSpecification",
            "negate": False,
            "required": True,
            "fields": field_values(spec_schema["fields"], value=X265_REGEX),
        }
        cfs["x265"] = call(
            "POST",
            base + "/customformat",
            key,
            {"name": "x265", "includeCustomFormatWhenRenaming": False, "specifications": [spec]},
        )
        log(f"{app}: custom format x265")
    x265_id = cfs["x265"]["id"]

    # Quality profile: 720p first, 1080p/480p fallbacks, no upgrades, x265 preferred
    profile_name = "Small 720p"
    profiles = {p["name"]: p for p in call("GET", base + "/qualityprofile", key)}
    schema = call("GET", base + "/qualityprofile/schema", key)
    wanted = set(cfg["allowed_qualities"])
    cutoff = None
    def item_name(item):
        return (item.get("quality") or {}).get("name") or item.get("name")

    # Sonarr/Radarr list qualities worst to best and grab the best acceptable
    # one, so order the allowed ones as configured (not by resolution).
    order = cfg["allowed_qualities"]
    schema["items"].sort(key=lambda i: order.index(item_name(i)) + 1 if item_name(i) in wanted else 0)
    for item in schema["items"]:
        name = item_name(item)
        item["allowed"] = name in wanted
        for sub in item.get("items", []):
            sub["allowed"] = item["allowed"]
        if name == cfg["cutoff_quality"]:
            cutoff = item.get("id") or item["quality"]["id"]
    if cutoff is None:
        raise SystemExit(f"{app}: cutoff quality {cfg['cutoff_quality']} not found")
    schema.update(
        name=profile_name,
        upgradeAllowed=False,
        cutoff=cutoff,
        minFormatScore=0,
        cutoffFormatScore=0,
    )
    for fmt in schema["formatItems"]:
        fmt["score"] = 100 if fmt["format"] == x265_id else 0
    if profile_name in profiles:
        schema["id"] = profiles[profile_name]["id"]
        call("PUT", f"{base}/qualityprofile/{schema['id']}", key, schema)
    else:
        schema.pop("id", None)
        profiles[profile_name] = call("POST", base + "/qualityprofile", key, schema)
        log(f"{app}: quality profile {profile_name}")
    profile_id = next(
        p["id"] for p in call("GET", base + "/qualityprofile", key) if p["name"] == profile_name
    )
    # Remove the stock profiles so every request lands on the small one
    for p in call("GET", base + "/qualityprofile", key):
        if p["id"] != profile_id:
            try:
                call("DELETE", f"{base}/qualityprofile/{p['id']}", key, quiet=True)
            except RuntimeError:
                pass  # in use by an existing title; leave it

    # Naming: simple names, no extra files
    naming = call("GET", base + "/config/naming", key)
    naming["renameEpisodes" if is_tv else "renameMovies"] = True
    call("PUT", base + "/config/naming/" + str(naming["id"]), key, naming)

    return {"profile_id": profile_id}


# --------------------------------------------------------------------------
# Prowlarr
# --------------------------------------------------------------------------
def set_min_seeders(indexer, minimum):
    """Set Prowlarr's per-indexer minimum seeders; returns True if it changed."""
    for field in indexer["fields"]:
        if field["name"] == "torrentBaseSettings.appMinimumSeeders":
            if field.get("value") == minimum:
                return False
            field["value"] = minimum
            return True
    return False


def provision_prowlarr(cfg, secrets):
    base = cfg["hosts"]["prowlarr"] + "/api/v1"
    key = secrets["arr_api_key"]
    wait_for("prowlarr", base + "/system/status", key)

    # Indexers (public trackers)
    have = {i["definitionName"] for i in call("GET", base + "/indexer", key)}
    schemas = {s["definitionName"]: s for s in call("GET", base + "/indexer/schema", key)}
    for definition in cfg["indexers"]:
        if definition in have:
            continue
        if definition not in schemas:
            log(f"prowlarr: indexer definition {definition} not available, skipping")
            continue
        item = schemas[definition]
        item["enable"] = True
        item["appProfileId"] = 1
        set_min_seeders(item, cfg["min_seeders"])
        try:
            call("POST", base + "/indexer?forceSave=true", key, item)
            log(f"prowlarr: indexer {definition}")
        except RuntimeError:
            log(f"prowlarr: could not add {definition}, continuing")

    # Enforce the minimum-seeders rule on indexers added by earlier runs too.
    # Sonarr/Radarr then refuse releases with fewer seeders than this.
    for indexer in call("GET", base + "/indexer", key):
        if set_min_seeders(indexer, cfg["min_seeders"]):
            call("PUT", f"{base}/indexer/{indexer['id']}?forceSave=true", key, indexer)
            log(f"prowlarr: {indexer['name']} minimum seeders -> {cfg['min_seeders']}")

    # Applications: push indexers to Sonarr and Radarr automatically
    apps = {a["implementation"] for a in call("GET", base + "/applications", key)}
    app_schemas = {a["implementation"]: a for a in call("GET", base + "/applications/schema", key)}
    for impl, app in (("Sonarr", "sonarr"), ("Radarr", "radarr")):
        if impl in apps:
            continue
        schema = app_schemas[impl]
        schema["name"] = impl
        schema["syncLevel"] = "fullSync"
        field_values(
            schema["fields"],
            prowlarrUrl=cfg["hosts"]["prowlarr"],
            baseUrl=cfg["hosts"][app],
            apiKey=key,
        )
        call("POST", base + "/applications?forceSave=true", key, schema)
        log(f"prowlarr: application {impl}")
    try:
        call("POST", base + "/command", key, {"name": "ApplicationIndexerSync"})
    except RuntimeError:
        pass


# --------------------------------------------------------------------------
# Jellyfin
# --------------------------------------------------------------------------
JF_AUTH = 'MediaBrowser Client="media-provision", Device="nixos", DeviceId="media-provision", Version="1.0"'


def jf_headers(token=None):
    value = JF_AUTH + (f', Token="{token}"' if token else "")
    return {"Authorization": value}


def provision_jellyfin(cfg, secrets):
    base = cfg["hosts"]["jellyfin"]
    wait_for("jellyfin", base + "/System/Info/Public")
    user, password = secrets["jellyfin_user"], secrets["jellyfin_password"]

    info = call("GET", base + "/System/Info/Public")
    if not info.get("StartupWizardCompleted"):
        call("POST", base + "/Startup/Configuration", None, {
            "ServerName": cfg["server_name"],
            "UICulture": "en-US",
            "MetadataCountryCode": "US",
            "PreferredMetadataLanguage": "en",
        })
        call("GET", base + "/Startup/User")  # creates the initial user row
        call("POST", base + "/Startup/User", None, {"Name": user, "Password": password})
        call("POST", base + "/Startup/RemoteAccess", None, {
            "EnableRemoteAccess": True,
            "EnableAutomaticPortMapping": False,
        })
        call("POST", base + "/Startup/Complete")
        log("jellyfin: setup wizard completed")

    try:
        auth = call(
            "POST", base + "/Users/AuthenticateByName", None,
            {"Username": user, "Pw": password}, headers=jf_headers(),
        )
    except RuntimeError:
        log("jellyfin: cannot log in with the stored credentials; skipping Jellyfin setup")
        return None
    token = auth["AccessToken"]
    hdrs = jf_headers(token)

    # Libraries
    have = {f["Name"] for f in call("GET", base + "/Library/VirtualFolders", None, headers=hdrs)}
    for name, ctype, path in cfg["libraries"]:
        if name in have:
            continue
        from urllib.parse import quote
        url = (f"{base}/Library/VirtualFolders?name={quote(name)}&collectionType={ctype}"
               "&refreshLibrary=false")
        call("POST", url, None, {"LibraryOptions": {
            "PathInfos": [{"Path": path}],
            "EnableRealtimeMonitor": True,
            "SaveLocalMetadata": False,
            "EnableChapterImageExtraction": False,
            "ExtractChapterImagesDuringLibraryScan": False,
        }}, headers=hdrs)
        log(f"jellyfin: library {name} -> {path}")

    # Long-lived API key for Seerr / Janitorr
    keys = call("GET", base + "/Auth/Keys", None, headers=hdrs)["Items"]
    if not any(k["AppName"] == "media-stack" for k in keys):
        call("POST", base + "/Auth/Keys?app=media-stack", None, headers=hdrs)
        keys = call("GET", base + "/Auth/Keys", None, headers=hdrs)["Items"]
    api_key = next(k["AccessToken"] for k in keys if k["AppName"] == "media-stack")
    return {"api_key": api_key, "user_id": auth["User"]["Id"], "token": token}


def provision_notify(cfg, secrets, jellyfin):
    """Tell Jellyfin to rescan as soon as Sonarr/Radarr import or delete something."""
    if jellyfin is None:
        log("notify: Jellyfin is not ready, skipping")
        return
    jf = urllib.parse.urlparse(cfg["hosts"]["jellyfin"])
    key = secrets["arr_api_key"]
    for app in ("sonarr", "radarr"):
        base = cfg["hosts"][app] + "/api/v3"
        if any(n["name"] == "Jellyfin" for n in call("GET", base + "/notification", key)):
            continue
        schema = next(
            n for n in call("GET", base + "/notification/schema", key)
            if n["implementation"] == "MediaBrowser"
        )
        schema["name"] = "Jellyfin"
        for flag in (
            "onDownload", "onUpgrade", "onRename", "onMovieDelete", "onMovieFileDelete",
            "onSeriesDelete", "onEpisodeFileDelete", "onMovieAdded", "onSeriesAdd",
        ):
            if flag in schema:
                schema[flag] = flag in (
                    "onDownload", "onUpgrade", "onRename", "onMovieDelete",
                    "onMovieFileDelete", "onSeriesDelete", "onEpisodeFileDelete",
                )
        field_values(
            schema["fields"],
            host=jf.hostname,
            port=jf.port or 8096,
            useSsl=False,
            apiKey=jellyfin["api_key"],
            notify=False,
            updateLibrary=True,
        )
        call("POST", base + "/notification?forceSave=true", key, schema)
        log(f"{app}: Jellyfin library-update notification")


# --------------------------------------------------------------------------
# Seerr
# --------------------------------------------------------------------------
def provision_seerr(cfg, secrets, jellyfin):
    base = cfg["hosts"]["seerr"] + "/api/v1"
    wait_for("seerr", base + "/status")
    if jellyfin is None:
        log("seerr: Jellyfin is not ready, skipping")
        return None
    opener = urllib.request.build_opener(
        urllib.request.HTTPCookieProcessor(http.cookiejar.CookieJar())
    )

    def seerr(method, path, body=None):
        return call(method, base + path, None, body, opener=opener)

    jf = urllib.parse.urlparse(cfg["hosts"]["jellyfin"])
    public = seerr("GET", "/settings/public")
    initialized = public["initialized"]
    configured = public["mediaServerType"] != 4  # 4 == not configured yet
    login = {"username": secrets["jellyfin_user"], "password": secrets["jellyfin_password"]}
    if not configured:
        login.update(
            hostname=jf.hostname,
            port=jf.port or 8096,
            useSsl=False,
            urlBase="",
            email="admin@localhost.invalid",
            serverType=2,
        )
    seerr("POST", "/auth/jellyfin", login)
    libs = seerr("GET", "/settings/jellyfin/library?sync=true")
    ids = ",".join(lib["id"] for lib in libs)
    seerr("GET", "/settings/jellyfin/library?enable=" + ids)
    if not initialized:
        seerr("POST", "/settings/initialize")
        log("seerr: initialized with Jellyfin")

    key = secrets["arr_api_key"]
    for app in ("radarr", "sonarr"):
        if seerr("GET", f"/settings/{app}"):
            continue
        parsed = urllib.parse.urlparse(cfg["hosts"][app])
        conn = {
            "hostname": parsed.hostname,
            "port": parsed.port,
            "apiKey": key,
            "useSsl": False,
            "baseUrl": "",
        }
        probe = seerr("POST", f"/settings/{app}/test", conn)
        profile = next(p for p in probe["profiles"] if p["name"] == "Small 720p")
        roots = cfg["root_folders"][app]
        entry = dict(
            conn,
            name=app.capitalize(),
            activeProfileId=profile["id"],
            activeProfileName=profile["name"],
            activeDirectory=roots[0],
            is4k=False,
            isDefault=True,
            syncEnabled=False,
            preventSearch=False,
            tagRequests=False,
            tags=[],
        )
        if app == "radarr":
            entry["minimumAvailability"] = "released"
        else:
            entry.update(
                activeAnimeProfileId=profile["id"],
                activeAnimeProfileName=profile["name"],
                activeAnimeDirectory=roots[1],
                seriesType="standard",
                animeSeriesType="anime",
                enableSeasonFolders=True,
            )
        seerr("POST", f"/settings/{app}", entry)
        log(f"seerr: connected to {app}")
    return {"api_key": seerr("GET", "/settings/main")["apiKey"]}


# --------------------------------------------------------------------------
# Janitorr (space-aware cleanup)
# --------------------------------------------------------------------------
def yaml_thresholds(table):
    return "\n".join(f"      {pct}: {age}" for pct, age in table)


def provision_janitorr(cfg, secrets, state):
    jf, seerr = state.get("jellyfin"), state.get("seerr")
    if not jf or not seerr:
        log("janitorr: Jellyfin/Seerr keys unavailable, skipping")
        return
    jc = cfg["janitorr"]
    key = secrets["arr_api_key"]
    movie = yaml_thresholds(jc["expiration"])
    text = f"""logging:
  level:
    com.github.schaka: INFO
  file:
    name: "/logs/janitorr.log"
file-system:
  access: true
  validate-seeding: false
  leaving-soon-dir: "{cfg['media_root']}/leaving-soon"
  media-server-leaving-soon-dir: "{cfg['media_root']}/leaving-soon"
  from-scratch: true
  free-space-check-dir: "{cfg['media_root']}"
application:
  dry-run: {str(jc['dry_run']).lower()}
  run-once: false
  whole-tv-show: false
  whole-show-seeding-check: false
  leaving-soon: 3d
  leaving-soon-threshold-offset-percent: 5
  exclusion-tags:
    - "janitorr_keep"
  media-deletion:
    enabled: true
    movie-expiration:
{movie}
    season-expiration:
{movie}
  tag-based-deletion:
    enabled: false
    minimum-free-disk-percent: 100
    schedules: []
  episode-deletion:
    enabled: false
    clean-older-seasons: false
    tag: janitorr_daily
    max-episodes: 10
    max-age: 30d
clients:
  default:
    connect-timeout: 60s
    read-timeout: 60s
    level: NONE
  sonarr:
    enabled: true
    url: "{cfg['hosts']['sonarr']}"
    api-key: "{key}"
    delete-empty-shows: true
    determine-age-by: MOST_RECENT
    import-exclusions: false
  radarr:
    enabled: true
    url: "{cfg['hosts']['radarr']}"
    api-key: "{key}"
    only-delete-files: false
    determine-age-by: most_recent
    import-exclusions: false
  bazarr:
    enabled: false
    url: "http://localhost:6767"
    api-key: "unused"
  jellyfin:
    enabled: true
    url: "{cfg['hosts']['jellyfin']}"
    api-key: "{jf['api_key']}"
    username: "{secrets['jellyfin_user']}"
    password: "{secrets['jellyfin_password']}"
    delete: true
    exclude-favorited: true
    leaving-soon-tv: "Shows (Leaving Soon)"
    leaving-soon-movies: "Movies (Leaving Soon)"
    leaving-soon-type: NONE
  emby:
    enabled: false
    url: "http://localhost:8096"
    api-key: "unused"
    username: "unused"
    password: "unused"
    delete: false
    exclude-favorited: false
    leaving-soon-tv: "Shows (Leaving Soon)"
    leaving-soon-movies: "Movies (Leaving Soon)"
    leaving-soon-type: NONE
  jellyseerr:
    enabled: true
    url: "{cfg['hosts']['seerr']}"
    api-key: "{seerr['api_key']}"
    match-server: false
  jellystat:
    enabled: false
    whole-tv-show: false
    url: "http://localhost:3000"
    api-key: "unused"
  streamystats:
    enabled: false
    whole-tv-show: false
    url: "http://localhost:3000"
    api-key: "unused"
  janitorr-stats:
    enabled: false
    url: "http://localhost:8080"
"""
    path = jc["config_path"]
    os.makedirs(os.path.dirname(path), exist_ok=True)
    old = open(path).read() if os.path.exists(path) else None
    if old != text:
        fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
        with os.fdopen(fd, "w") as f:
            f.write(text)
        os.chmod(path, 0o600)
        log("janitorr: wrote config")
        if jc.get("restart_cmd"):
            os.system(jc["restart_cmd"])


def main():
    cfg = json.load(open(sys.argv[1]))
    secrets = json.load(open(cfg["secrets_file"]))
    stages = sys.argv[2:] or ["arr", "prowlarr", "jellyfin", "notify", "seerr", "janitorr", "search"]
    state = {}
    failures = []

    def run(name, fn):
        if name not in stages:
            return None
        try:
            return fn()
        except (RuntimeError, SystemExit, KeyError, StopIteration) as err:
            log(f"stage {name} failed: {err!r}")
            failures.append(name)
            return None

    run("arr", lambda: [provision_arr(a, cfg, secrets) for a in ("sonarr", "radarr")])
    run("prowlarr", lambda: provision_prowlarr(cfg, secrets))
    state["jellyfin"] = run("jellyfin", lambda: provision_jellyfin(cfg, secrets))
    run("notify", lambda: provision_notify(cfg, secrets, state["jellyfin"]))
    state["seerr"] = run("seerr", lambda: provision_seerr(cfg, secrets, state["jellyfin"]))
    run("janitorr", lambda: provision_janitorr(cfg, secrets, state))
    run("search", lambda: search_missing(cfg, secrets))
    log("finished; failed stages: " + (", ".join(failures) or "none"))
    sys.exit(1 if failures else 0)


def search_missing(cfg, secrets):
    """Retry anything requested but not yet found (old or rarely-seeded titles)."""
    key = secrets["arr_api_key"]
    for app, command in (("sonarr", "MissingEpisodeSearch"), ("radarr", "MissingMoviesSearch")):
        call("POST", cfg["hosts"][app] + "/api/v3/command", key, {"name": command})
        log(f"{app}: queued {command}")


if __name__ == "__main__":
    main()
