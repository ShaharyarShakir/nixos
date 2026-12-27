# Keeps the disk from filling up on its own. Nothing here touches personal
# data, VM disks or git worktrees; those only raise a warning (disk-alert).
{ config, lib, pkgs, ... }:

let
  user = "shaharyar";
  sysPath = "PATH=/run/wrappers/bin:/run/current-system/sw/bin";

  devClean = pkgs.writeShellApplication {
    name = "dev-clean";
    runtimeInputs = with pkgs; [ coreutils findutils git ];
    text = builtins.readFile ./housekeeping/dev-clean.sh;
  };

  t3WorktreeClean = pkgs.writeShellApplication {
    name = "t3-worktree-clean";
    runtimeInputs = with pkgs; [ coreutils findutils git gnugrep ];
    text = builtins.readFile ./housekeeping/t3-worktree-clean.sh;
  };

  pruneContainers = pkgs.writeShellScript "prune-containers" ''
    export ${sysPath}
    # Unused images older than a week only; containers and volumes are kept.
    command -v podman >/dev/null && podman image prune -af --filter until=168h || true
    command -v docker >/dev/null && docker image prune -af --filter until=168h || true
    command -v flatpak >/dev/null && flatpak uninstall --user --unused -y || true
  '';

  diskAlert = pkgs.writeShellScript "disk-alert" ''
    export ${sysPath}
    used=$(df --output=pcent / | tail -1 | tr -dc 0-9)
    [ "$used" -ge 85 ] || exit 0
    stamp="''${XDG_RUNTIME_DIR:-/tmp}/disk-alert.stamp"
    # At most one notification a day.
    if [ -e "$stamp" ] && [ -z "$(find "$stamp" -mmin +1440)" ]; then exit 0; fi
    touch "$stamp"
    top=$(du -xh --max-depth=2 "$HOME" 2>/dev/null | sort -rh | sed -n 2,6p | tr '\t' ' ')
    ${pkgs.libnotify}/bin/notify-send -u critical "Disk is $used% full" "Biggest folders:
$top"
  '';

  timer = onCalendar: {
    wantedBy = [ "timers.target" ];
    timerConfig = {
      OnCalendar = onCalendar;
      Persistent = true;
      RandomizedDelaySec = "30m";
    };
  };
in
{
  # Garbage-collect during a build when free space runs low (< 10 GiB free,
  # collects until 20 GiB are free). Weekly gc, optimise and the 5-generation
  # boot limit are already set in core.nix.
  nix.settings = {
    min-free = 10 * 1024 * 1024 * 1024;
    max-free = 20 * 1024 * 1024 * 1024;
  };

  services.journald.extraConfig = ''
    SystemMaxUse=200M
    RuntimeMaxUse=100M
  '';
  systemd.coredump.enable = false;

  # Session scratch files from Claude Code and other tools.
  systemd.tmpfiles.rules = [
    "e /tmp/claude-1000 - - - 7d"
  ];

  environment.systemPackages = [ devClean t3WorktreeClean ];

  systemd.user.services = {
    dev-clean = {
      description = "Remove rebuildable build output from git projects";
      serviceConfig = {
        Type = "oneshot";
        ExecStart = "${devClean}/bin/dev-clean";
        Nice = 19;
        IOSchedulingClass = "idle";
      };
    };
    t3-worktree-clean = {
      description = "Remove clean, fully pushed T3 Code worktrees";
      serviceConfig = {
        Type = "oneshot";
        ExecStart = "${t3WorktreeClean}/bin/t3-worktree-clean";
        Nice = 19;
        IOSchedulingClass = "idle";
      };
    };
    prune-containers = {
      description = "Remove unused container images and Flatpak runtimes";
      serviceConfig = {
        Type = "oneshot";
        ExecStart = pruneContainers;
        Nice = 19;
        IOSchedulingClass = "idle";
      };
    };
    disk-alert = {
      description = "Warn when the root disk is nearly full";
      serviceConfig = {
        Type = "oneshot";
        ExecStart = diskAlert;
      };
    };
  };

  systemd.user.timers = {
    dev-clean = timer "weekly";
    t3-worktree-clean = timer "weekly";
    prune-containers = timer "weekly";
    disk-alert = {
      wantedBy = [ "timers.target" ];
      timerConfig = {
        OnBootSec = "5min";
        OnUnitActiveSec = "30min";
      };
    };
  };
}
