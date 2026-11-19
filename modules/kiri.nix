{
  config,
  lib,
  pkgs,
  inputs,
  ...
}:

let
  cfg = config.virtualisation.kiri;
  defaultPackage = inputs.self.packages.${pkgs.stdenv.hostPlatform.system}.kiri;
in
{
  options.virtualisation.kiri = {
    enable = lib.mkEnableOption "Kiri container runtime and engine";

    package = lib.mkOption {
      type = lib.types.package;
      default = defaultPackage;
      defaultText = lib.literalExpression "inputs.self.packages.\${pkgs.stdenv.hostPlatform.system}.kiri";
      description = "The Kiri package to use.";
    };

    autoStart = lib.mkOption {
      type = lib.types.bool;
      default = true;
      description = "Whether to automatically start the Kiri daemon on boot.";
    };
  };

  config = lib.mkIf cfg.enable {
    environment.systemPackages = [ cfg.package ];

    users.groups.kiri = { };

    systemd.services.kiri = {
      description = "Kiri container engine";
      documentation = [ "https://runkiri.com" ];
      after = [ "network-online.target" ];
      wants = [ "network-online.target" ];
      wantedBy = lib.mkIf cfg.autoStart [ "multi-user.target" ];
      path = [
        cfg.package
        pkgs.coreutils
        pkgs.bash
        pkgs.util-linux
        pkgs.iproute2
        pkgs.iptables
        pkgs.nftables
      ];
      serviceConfig = {
        ExecStart = "${cfg.package}/bin/kiri daemon";
        Environment = [
          "KIRI_SOCKET=/run/kiri/docker.sock"
          "KIRI_SOCKET_GROUP=kiri"
          "HOME=/var/lib/kiri-daemon"
        ];
        Delegate = true;
        KillMode = "mixed";
        Restart = "on-failure";
        ExecStartPost = "-${pkgs.bash}/bin/sh -c '[ \"$$(readlink /run/docker.sock)\" = /run/kiri/docker.sock ] || [ -e /run/docker.sock ] || [ -L /run/docker.sock ] || ln -s /run/kiri/docker.sock /run/docker.sock'";
        ExecStopPost = "-${pkgs.bash}/bin/sh -c '[ \"$$(readlink /run/docker.sock)\" != /run/kiri/docker.sock ] || rm -f /run/docker.sock'";
        RuntimeDirectory = "kiri";
        RuntimeDirectoryMode = "0755";
        StateDirectory = "kiri-daemon";
        StateDirectoryMode = "0700";
        UMask = "0027";
      };
    };

    systemd.tmpfiles.rules = [
      "L+ /usr/lib/kiri - - - - ${cfg.package}/lib/kiri"
      "L+ /usr/bin/kiri - - - - ${cfg.package}/bin/kiri"
      "L+ /usr/bin/kiri-init - - - - ${cfg.package}/bin/kiri-init"
    ];
  };
}
