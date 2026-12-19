{
  config,
  lib,
  pkgs,
  ...
}:

# Self-managing media stack: search in Seerr -> Sonarr/Radarr pick a small 720p
# release via Prowlarr -> qBittorrent downloads -> Jellyfin plays it.
# Janitorr deletes old media when the 20 GiB media disk fills up.
# Everything is provisioned automatically by modules/media-server/provision.py.

let
  # ---------------------------------------------------------------- knobs
  mediaSizeGiB = 50;
  # Releases with fewer seeders than this are never grabbed (stuck torrents waste time).
  # Raise for reliability, lower for obscure or old titles.
  minSeeders = 5;
  mediaImage = "/var/lib/media.img";
  mediaRoot = "/srv/media";
  stateDir = "/var/lib/media-stack";
  jellyfinUser = "shaharyar";

  ports = {
    jellyfin = 8096;
    seerr = 5055;
    sonarr = 8989;
    radarr = 7878;
    prowlarr = 9696;
    qbittorrent = 8080;
    torrent = 51413;
  };
  local = "http://127.0.0.1";

  trackers = [
    "udp://tracker.opentrackr.org:1337/announce"
    "udp://open.demonii.com:1337/announce"
    "udp://open.stealth.si:80/announce"
    "udp://exodus.desync.com:6969/announce"
    "udp://tracker.torrent.eu.org:451/announce"
    "udp://explodie.org:6969/announce"
    "udp://tracker.tiny-vps.com:6969/announce"
    "udp://tracker.openbittorrent.com:6969/announce"
    "udp://opentracker.i2p.rocks:6969/announce"
    "udp://p4p.arenabg.com:1337/announce"
  ];

  # MB per minute of runtime. 720p episode (45 min) tops out around 540 MB,
  # a 2 hour movie around 1.2 GB. Minimums are 0 so tiny encodes are welcome.
  provisionConfig = pkgs.writeText "media-provision.json" (
    builtins.toJSON {
      secrets_file = "${stateDir}/secrets.json";
      server_name = "nixos";
      min_seeders = minSeeders;
      media_root = mediaRoot;
      hosts = {
        sonarr = "${local}:${toString ports.sonarr}";
        radarr = "${local}:${toString ports.radarr}";
        prowlarr = "${local}:${toString ports.prowlarr}";
        jellyfin = "${local}:${toString ports.jellyfin}";
        seerr = "${local}:${toString ports.seerr}";
      };
      ports = {
        qbittorrent = ports.qbittorrent;
      };
      root_folders = {
        sonarr = [
          "${mediaRoot}/library/tv"
          "${mediaRoot}/library/anime"
        ];
        radarr = [ "${mediaRoot}/library/movies" ];
      };
      libraries = [
        [
          "Movies"
          "movies"
          "${mediaRoot}/library/movies"
        ]
        [
          "TV Shows"
          "tvshows"
          "${mediaRoot}/library/tv"
        ]
        [
          "Anime"
          "tvshows"
          "${mediaRoot}/library/anime"
        ]
      ];
      limits = {
        min_free_import_mb = 2000;
        series = {
          sd = {
            min = 0;
            preferred = 2;
            max = 5;
          };
          hd720 = {
            min = 0;
            preferred = 4;
            max = 14;
          };
          # Fallback tier: only used when no 720p release is acceptable
          hd1080 = {
            min = 0;
            preferred = 8;
            max = 18;
          };
        };
        movies = {
          sd = {
            min = 0;
            preferred = 3;
            max = 6;
          };
          hd720 = {
            min = 0;
            preferred = 5;
            max = 10;
          };
          hd1080 = {
            min = 0;
            preferred = 8;
            max = 14;
          };
        };
      };
      # Worst to best: the grabber takes the best quality that has an
      # acceptable (size-capped) release, so 1080p is a fallback that is only
      # used when no 720p release fits.
      allowed_qualities = [
        "SDTV"
        "DVD"
        "WEB 480p"
        "Bluray-480p"
        "HDTV-1080p"
        "Bluray-1080p"
        "WEB 1080p"
        "HDTV-720p"
        "WEB 720p"
        "Bluray-720p"
      ];
      cutoff_quality = "Bluray-720p";
      indexers = [
        "nyaasi"
        "animetosho-xyz"
        "tokyotosho"
        "Anidex"
        "SubsPlease"
        "yts"
        "eztv"
        "thepiratebay"
        "limetorrents"
        "Knaben"
        "torrentdownloads"
        "uindex"
      ];
      janitorr = {
        config_path = "/var/lib/janitorr/config/application.yml";
        dry_run = false;
        restart_cmd = "${pkgs.systemd}/bin/systemctl --no-block restart docker-janitorr.service";
        # free disk % -> delete media older than this (older = grabbed earlier)
        expiration = [
          [
            8
            "2d"
          ]
          [
            15
            "7d"
          ]
          [
            25
            "21d"
          ]
          [
            35
            "45d"
          ]
          [
            50
            "90d"
          ]
        ];
      };
    }
  );

  provisionScript = pkgs.writeScript "media-provision" (
    "#!${pkgs.python3}/bin/python3 -I\n" + builtins.readFile ./media-server/provision.py
  );

  arrServices = [
    "sonarr"
    "radarr"
    "prowlarr"
  ];
  mediaServices = arrServices ++ [
    "qbittorrent"
    "jellyfin"
    "seerr"
  ];
in
{
  imports = [ ./media-on-demand.nix ];

  # ================================================================ storage
  # A fixed-size ext4 image keeps all media inside a hard 50 GiB budget, so a
  # runaway download can never fill the root disk. The image is sparse: it only
  # uses real space for the data you actually keep.
  system.activationScripts.mediaImage = {
    deps = [ ];
    text = ''
      if [ ! -e ${mediaImage} ]; then
        ${pkgs.coreutils}/bin/truncate -s ${toString mediaSizeGiB}G ${mediaImage}
        ${pkgs.coreutils}/bin/chmod 600 ${mediaImage}
        ${pkgs.e2fsprogs}/bin/mkfs.ext4 -q -F -m 0 -N 60000 -J size=16 -L media \
          -E lazy_itable_init=1,lazy_journal_init=1,nodiscard ${mediaImage}
      fi
    '';
  };

  fileSystems.${mediaRoot} = {
    device = mediaImage;
    fsType = "ext4";
    options = [
      "loop"
      "noatime"
      "nofail"
      "x-systemd.device-timeout=10s"
    ];
  };

  # Swap: swap.nix keeps a (shrunk, 6 GiB) swapfile next to the swap partition;
  # zram adds fast compressed swap on top. Total stays well above plain RAM.
  zramSwap = {
    enable = true;
    memoryPercent = 50;
  };

  nix.optimise.automatic = true;

  # ============================================================ desktop apps
  # Zenith: one native app for Jellyfin playback + Seerr requests.
  # Jellyfin Desktop: mpv-based native player, kept as a fallback.
  environment.systemPackages = [
    (pkgs.callPackage ../packages/zenith.nix { })
    pkgs.jellyfin-desktop
  ];

  # ================================================================== users
  users.groups.media = { };
  users.users.shaharyar.extraGroups = [ "media" ];
  users.users.jellyfin.extraGroups = [
    "media"
    "render"
    "video"
  ];

  # ============================================================== services
  services.jellyfin = {
    enable = true;
    openFirewall = false;
    hardwareAcceleration = {
      enable = true;
      type = "vaapi";
      device = "/dev/dri/renderD128";
    };
  };

  hardware.graphics = {
    enable = true;
    extraPackages = [ pkgs.intel-media-driver ];
  };

  services.seerr.enable = true;

  services.prowlarr = {
    enable = true;
    environmentFiles = [ "${stateDir}/prowlarr.env" ];
    settings = {
      server = {
        port = ports.prowlarr;
        bindaddress = "127.0.0.1";
      };
      auth = {
        method = "External";
        required = "DisabledForLocalAddresses";
      };
      update.mechanism = "external";
    };
  };

  services.sonarr = {
    enable = true;
    group = "media";
    environmentFiles = [ "${stateDir}/sonarr.env" ];
    settings = {
      server = {
        port = ports.sonarr;
        bindaddress = "127.0.0.1";
      };
      auth = {
        method = "External";
        required = "DisabledForLocalAddresses";
      };
      update.mechanism = "external";
    };
  };

  services.radarr = {
    enable = true;
    group = "media";
    environmentFiles = [ "${stateDir}/radarr.env" ];
    settings = {
      server = {
        port = ports.radarr;
        bindaddress = "127.0.0.1";
      };
      auth = {
        method = "External";
        required = "DisabledForLocalAddresses";
      };
      update.mechanism = "external";
    };
  };

  services.qbittorrent = {
    enable = true;
    user = "qbittorrent";
    group = "media";
    webuiPort = ports.qbittorrent;
    torrentingPort = ports.torrent;
    extraArgs = [ "--confirm-legal-notice" ];
    serverConfig = {
      LegalNotice.Accepted = true;
      # Without this, qBittorrent re-runs its settings migration on every start
      # and resets the share-limit action below.
      Meta.MigrationVersion = 8;
      Preferences = {
        WebUI = {
          Address = "127.0.0.1";
          # Sonarr/Radarr/Seerr run on this machine; nothing else can reach it.
          LocalHostAuth = false;
          HostHeaderValidation = false;
          CSRFProtection = false;
        };
        General.Locale = "en";
      };
      BitTorrent.Session = {
        DefaultSavePath = "${mediaRoot}/downloads/complete";
        TempPath = "${mediaRoot}/downloads/incomplete";
        TempPathEnabled = true;
        # Seed to ratio 1 (or 60 min), then stop the torrent. Sonarr/Radarr then
        # remove it together with its download copy (they refuse a qBittorrent
        # that deletes torrents itself). The library copy is a hardlink, so
        # nothing is lost and the downloads folder never grows.
        GlobalMaxRatio = 1;
        GlobalMaxSeedingMinutes = 60;
        ShareLimitAction = "Stop";
        QueueingSystemEnabled = true;
        MaxActiveDownloads = 3;
        MaxActiveTorrents = 5;
        MaxActiveCheckingTorrents = 1;
        # Old shows often have few peers; ask every public tracker and the DHT.
        DHTEnabled = true;
        PeXEnabled = true;
        LSDEnabled = true;
        AnnounceToAllTrackers = true;
        AddTrackersEnabled = true;
        AdditionalTrackers = lib.concatStringsSep "\\n" trackers;
        IgnoreSlowTorrentsForQueueing = true;
        SlowTorrentsDownloadRate = 5;
        SlowTorrentsInactivityTimer = 600;
      };
    };
  };

  # ================================================================= cleanup
  virtualisation.oci-containers = {
    backend = "docker";
    containers.janitorr = {
      image = "ghcr.io/schaka/janitorr:jvm-stable";
      autoStart = true;
      volumes = [
        "/var/lib/janitorr/config/application.yml:/config/application.yml:ro"
        "/var/lib/janitorr/logs:/logs"
        "${mediaRoot}:${mediaRoot}"
      ];
      extraOptions = [
        "--network=host"
        "--memory=256m"
        # The config holds API keys and is root-only (0600).
        "--user=0:0"
      ];
    };
  };

  # ============================================================== plumbing
  systemd.services = lib.mkMerge [
    # Grow an existing image when mediaSizeGiB is raised (the activation script
    # above only creates a new one). Never shrinks. Online resize, no unmount.
    { media-grow = {
    description = "Grow the media image to ${toString mediaSizeGiB} GiB";
    wantedBy = [ "multi-user.target" ];
    unitConfig.RequiresMountsFor = mediaRoot;
    serviceConfig = {
      Type = "oneshot";
      RemainAfterExit = true;
    };
    path = with pkgs; [ coreutils util-linux e2fsprogs gnugrep ];
    script = ''
      want=$(( ${toString mediaSizeGiB} * 1024 * 1024 * 1024 ))
      have=$(stat -c %s ${mediaImage})
      if [ "$have" -lt "$want" ]; then
        truncate -s "$want" ${mediaImage}
        dev=$(losetup -j ${mediaImage} | cut -d: -f1 | head -1)
        losetup -c "$dev"
        resize2fs "$dev"
      fi
    '';
  }; }
    # Group-writable files so Jellyfin/Janitorr can delete what Sonarr imported.
    {
      sonarr.serviceConfig.UMask = lib.mkForce "0002";
      radarr.serviceConfig.UMask = lib.mkForce "0002";
      qbittorrent.serviceConfig.UMask = lib.mkForce "0002";
      jellyfin.environment.LIBVA_DRIVER_NAME = "iHD";
    }
    {
      # Publish the localhost-only web UIs on the tailnet (HTTPS, tailnet members
      # only): https://nixos.<tailnet>.ts.net:<port>. Jellyfin (8096) and Seerr
      # (5055) already listen on all interfaces, so they need no proxy.
      media-tailscale-serve = {
        description = "Expose media web UIs over Tailscale";
        # Started by a timer so it never delays login
        after = [
          "tailscaled.service"
          "network-online.target"
        ];
        wants = [ "network-online.target" ];
        path = [ config.services.tailscale.package ];
        serviceConfig = {
          Type = "oneshot";
          RemainAfterExit = true;
          Restart = "on-failure";
          RestartSec = 30;
        };
        script = ''
          for p in ${toString (with ports; [ qbittorrent sonarr radarr prowlarr ])}; do
            tailscale serve --bg --https="$p" "http://127.0.0.1:$p"
          done
        '';
      };
    }
    (lib.genAttrs mediaServices (_: {
      after = [
        "media-state-reset.service"
        "media-dirs.service"
      ];
      requires = [ "media-dirs.service" ];
    }))
    {
      # Directories on the media disk, created once it is mounted.
      media-dirs = {
        description = "Create media directories";
        unitConfig.RequiresMountsFor = [ mediaRoot ];
        wantedBy = [ "multi-user.target" ];
        before = map (n: "${n}.service") mediaServices;
        serviceConfig = {
          Type = "oneshot";
          RemainAfterExit = true;
        };
        after = [ "media-state-reset.service" ];
        script = ''
          # The one-time reset may have deleted state dirs that systemd-tmpfiles
          # had already created; recreate them before the services start.
          ${config.systemd.package}/bin/systemd-tmpfiles --create --prefix=/var/lib
          for d in "" /library /library/movies /library/tv /library/anime \
                   /downloads /downloads/complete /downloads/incomplete /leaving-soon; do
            ${pkgs.coreutils}/bin/install -d -m 2775 -o root -g media "${mediaRoot}$d"
          done
          ${pkgs.coreutils}/bin/chown -R qbittorrent:media ${mediaRoot}/downloads
          ${pkgs.coreutils}/bin/install -d -m 0755 /var/lib/janitorr/config /var/lib/janitorr/logs
        '';
      };

      # API keys and the Jellyfin admin password, generated once.
      media-secrets = {
        description = "Generate media stack secrets";
        wantedBy = [ "multi-user.target" ];
        before = map (n: "${n}.service") arrServices ++ [ "media-provision.service" ];
        path = [
          pkgs.openssl
          pkgs.coreutils
          pkgs.gnugrep
        ];
        serviceConfig = {
          Type = "oneshot";
          RemainAfterExit = true;
        };
        script = ''
          install -d -m 0750 -o root -g media ${stateDir}
          if [ ! -s ${stateDir}/secrets.json ]; then
            key=$(openssl rand -hex 16)
            pass=$(openssl rand -base64 18 | tr -dc 'A-Za-z0-9' | head -c 20)
            umask 077
            printf '{"arr_api_key":"%s","jellyfin_user":"%s","jellyfin_password":"%s"}\n' \
              "$key" "${jellyfinUser}" "$pass" > ${stateDir}/secrets.json
            for app in SONARR RADARR PROWLARR; do
              lower=$(echo "$app" | tr 'A-Z' 'a-z')
              printf '%s__AUTH__APIKEY=%s\n' "$app" "$key" > ${stateDir}/$lower.env
            done
            cat > ${stateDir}/credentials.txt <<EOF
          Jellyfin / Seerr login
            user:     ${jellyfinUser}
            password: $pass
          Jellyfin: http://localhost:${toString ports.jellyfin}
          Seerr (search + request): http://localhost:${toString ports.seerr}
          EOF
            chgrp media ${stateDir}/credentials.txt
            chmod 0640 ${stateDir}/credentials.txt
          fi
        '';
      };

      # One-time cleanup of state left behind by the previous media stack, which
      # would otherwise block automatic setup (unknown Jellyfin admin password).
      media-state-reset = {
        description = "Reset leftover media service state (one time)";
        wantedBy = [ "multi-user.target" ];
        before = map (n: "${n}.service") mediaServices ++ [ "media-secrets.service" ];
        unitConfig.ConditionPathExists = "!/var/lib/media-stack-reset-v1";
        serviceConfig = {
          Type = "oneshot";
          RemainAfterExit = true;
        };
        script = ''
          for d in jellyfin sonarr radarr qBittorrent bazarr shoko private/seerr private/prowlarr private/shoko seerr prowlarr shoko; do
            ${pkgs.coreutils}/bin/rm -rf "/var/lib/$d"
          done
          ${pkgs.coreutils}/bin/rm -rf ${stateDir}
          ${pkgs.coreutils}/bin/touch /var/lib/media-stack-reset-v1
        '';
      };

      # Configure everything over the APIs; re-runs daily to retry indexers and
      # search again for titles that had no seeders yet.
      media-provision = {
        description = "Provision media stack";
        # Started by a timer so it never delays login
        after = map (n: "${n}.service") mediaServices ++ [
          "media-secrets.service"
          "media-dirs.service"
          "docker.service"
        ];
        wants = [ "media-secrets.service" ];
        serviceConfig = {
          Type = "oneshot";
          ExecStart = "${provisionScript} ${provisionConfig}";
          Restart = "on-failure";
          RestartSec = "90s";
        };
        startLimitBurst = 6;
        startLimitIntervalSec = 1800;
      };

      docker-janitorr = {
        # No ordering on media-provision: provision restarts this unit itself
        # once the config exists (an After= here would deadlock the two).
        after = [ "media-dirs.service" ];
        unitConfig.ConditionPathExists = "/var/lib/janitorr/config/application.yml";
      };
    }
  ];

  systemd.timers.media-tailscale-serve = {
    wantedBy = [ "timers.target" ];
    timerConfig.OnBootSec = "30s";
  };

  systemd.timers.media-provision = {
    wantedBy = [ "timers.target" ];
    timerConfig = {
      OnBootSec = "1min";
      OnCalendar = "daily";
      Persistent = true;
    };
  };
}
