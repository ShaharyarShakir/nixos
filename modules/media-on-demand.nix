{ config, lib, pkgs, ... }:

# Makes the media stack (media-server.nix) run only when needed.
#   - nothing media related starts at boot
#   - opening Zenith / Jellyfin Desktop, or `media on`, starts it
#   - it stops after idleMinutes with nothing open or transferring
#   - it wakes every few hours to fetch new episodes, then stops again
# Remove the import in media-server.nix to go back to always-on.

let
  idleMinutes = 20;
  wakeCalendar = "*-*-* 00/6:00:00";
  user = "shaharyar";

  services = [
    "sonarr" "radarr" "prowlarr" "qbittorrent" "jellyfin" "seerr"
    "docker-janitorr" "media-provision"
  ];

  idleWatch = pkgs.writeScript "media-idle" ''
    #!${pkgs.python3}/bin/python3 -I
    import glob, json, re, subprocess, time, urllib.request

    LIMIT = ${toString idleMinutes} * 60

    def run(*cmd):
        return subprocess.run(cmd, capture_output=True, text=True).stdout

    def app_open():
        # Launchers below put each app in a media-app-*.scope.
        if glob.glob("/sys/fs/cgroup/user.slice/**/media-app-*.scope", recursive=True):
            return True
        # Browser on Seerr (nothing else connects to it), or a player on Jellyfin.
        if run("${pkgs.iproute2}/bin/ss", "-Htn", "state", "established", "sport = :5055").strip():
            return True
        out = run("${pkgs.iproute2}/bin/ss", "-Htnp", "state", "established", "dport = :8096")
        return bool(re.search(r'\("[^"]*(brave|chrom|firefox|zen|mpv|vlc)', out))

    def transferring():
        try:
            with urllib.request.urlopen("http://127.0.0.1:8080/api/v2/torrents/info", timeout=10) as r:
                torrents = json.load(r)
        except Exception:
            return False
        for t in torrents:
            s = t["state"]
            if s in ("downloading", "forcedDL", "uploading", "forcedUP", "moving") or s.startswith("checking"):
                return True
            if s == "metaDL" and time.time() - t["added_on"] < 1800:
                return True
            # still owed seeding (ratio 1 or 60 minutes)
            if s == "stalledUP" and t["ratio"] < 1 and t["seeding_time"] < 3600:
                return True
        return False

    idle_since = time.monotonic()
    while True:
        time.sleep(60)
        if app_open() or transferring():
            idle_since = time.monotonic()
        elif time.monotonic() - idle_since >= LIMIT:
            print("media stack idle, stopping")
            run("${config.systemd.package}/bin/systemctl", "--no-block", "stop", "media-stack.target")
            break
  '';

  systemctl = "${config.systemd.package}/bin/systemctl";

  media = pkgs.writeShellScriptBin "media" ''
    case "''${1:-status}" in
      on)
        ${systemctl} start --no-block media-stack.target || exit 1
        for port in 8096 5055; do
          for _ in $(seq 90); do
            ${pkgs.curl}/bin/curl -s -o /dev/null -m 2 "http://127.0.0.1:$port" && break
            sleep 1
          done
        done ;;
      off) ${systemctl} stop media-stack.target ;;
      status)
        for u in media-stack.target ${toString (map (s: "${s}.service") services)}; do
          printf '%-26s %s\n' "$u" "$(${systemctl} is-active $u)"
        done ;;
      *) echo "usage: media [on|off|status]"; exit 1 ;;
    esac
  '';

  launcher = name: package: lib.hiPrio (pkgs.writeShellScriptBin name ''
    ${media}/bin/media on
    exec ${config.systemd.package}/bin/systemd-run --user --scope --quiet --collect \
      --unit="media-app-$$" -- ${lib.getExe' package name} "$@"
  '');
in
{
  environment.systemPackages = [
    media
    (launcher "zenith" (pkgs.callPackage ../packages/zenith.nix { }))
    (launcher "jellyfin-desktop" pkgs.jellyfin-desktop)
  ];

  systemd.targets.media-stack = {
    description = "On-demand media stack";
  };

  systemd.services = lib.mkMerge [
    (lib.genAttrs services (_: {
      wantedBy = lib.mkForce [ "media-stack.target" ];
      partOf = [ "media-stack.target" ];
    }))
    {
      media-idle = {
        description = "Stop the media stack when idle";
        wantedBy = [ "media-stack.target" ];
        partOf = [ "media-stack.target" ];
        serviceConfig.ExecStart = idleWatch;
      };
      # The JVM exits 143 on a normal stop; that is not a failure.
      docker-janitorr.serviceConfig.SuccessExitStatus = 143;
      # A library scan or transcode must not take over the laptop.
      jellyfin.serviceConfig.CPUQuota = "300%";
    }
  ];

  virtualisation.oci-containers.containers.janitorr.autoStart = lib.mkForce false;

  # Boot-time timers are replaced by the target (no remote access for now,
  # so the Tailscale proxy is not started either).
  systemd.timers.media-provision.wantedBy = lib.mkForce [ ];
  systemd.timers.media-tailscale-serve.wantedBy = lib.mkForce [ ];

  systemd.timers.media-stack-wake = {
    wantedBy = [ "timers.target" ];
    timerConfig = {
      OnCalendar = wakeCalendar;
      Unit = "media-stack.target";
    };
  };

  security.polkit.enable = true;
  security.polkit.extraConfig = ''
    polkit.addRule(function(action, subject) {
      if (action.id == "org.freedesktop.systemd1.manage-units" &&
          action.lookup("unit") == "media-stack.target" &&
          subject.user == "${user}") {
        return polkit.Result.YES;
      }
    });
  '';
}
