{
  config,
  lib,
  pkgs,
  inputs,
  ...
}:

let
  cfg = config.services.multipass;
  defaultPackage = inputs.nixpkgs-25-05.legacyPackages.${pkgs.stdenv.hostPlatform.system}.multipass;
in
{
  options = {
    services.multipass = {
      enable = lib.mkEnableOption "Multipass, a simple manager for virtualised Ubuntu instances";

      logLevel = lib.mkOption {
        type = lib.types.enum [
          "error"
          "warning"
          "info"
          "debug"
          "trace"
        ];
        default = "debug";
        description = ''
          The logging verbosity of the multipassd binary.
        '';
      };

      package = lib.mkOption {
        type = lib.types.package;
        default = defaultPackage;
        defaultText = lib.literalExpression "inputs.nixpkgs-25-05.legacyPackages.\${pkgs.stdenv.hostPlatform.system}.multipass";
        description = "The multipass package to use.";
      };
    };
  };

  config = lib.mkIf cfg.enable {
    environment.systemPackages = [ cfg.package ];

    networking.firewall.trustedInterfaces = [
      "mpqemubr0"
      "mpqemubrzone+"
    ];

    systemd.tmpfiles.rules = [
      "d /usr/local 0755 root root -"
      "d /usr/local/etc 0755 root root -"
      "d /usr/local/etc/multipassd 0755 root root -"
    ];

    systemd.services.multipass = {
      description = "Multipass orchestrates virtual Ubuntu instances.";

      wantedBy = [ "multi-user.target" ];
      wants = [ "network-online.target" ];
      after = [ "network-online.target" ];

      path = [
        pkgs.iptables
        pkgs.iproute2
        pkgs.dnsmasq
      ];

      environment = {
        "XDG_DATA_HOME" = "/var/lib/multipass/data";
        "XDG_CACHE_HOME" = "/var/lib/multipass/cache";
        "XDG_CONFIG_HOME" = "/var/lib/multipass/config";
      };

      serviceConfig = {
        # This kernel has no legacy iptables. multipassd falls back to
        # iptables-legacy when iptables-nft has no rules or chains, so create an
        # empty chain first. The "-" ignores "chain already exists".
        ExecStartPre = "-${pkgs.iptables}/bin/iptables-nft --wait -N MULTIPASS-USE-NFT";
        ExecStart = "${cfg.package}/bin/multipassd --logger platform --verbosity ${cfg.logLevel}";
        ExecStartPost = "${pkgs.writeShellScript "multipass-post-start" ''
          for i in $(${pkgs.coreutils}/bin/seq 1 50); do
            if [ -S /run/multipass_socket ]; then
              ${pkgs.coreutils}/bin/chmod 0666 /run/multipass_socket
              break
            fi
            ${pkgs.coreutils}/bin/sleep 0.1
          done
          if [ -d /usr/local/etc/multipassd ]; then
            ${pkgs.coreutils}/bin/chmod -R a+rX /usr/local
          fi
        ''}";
        SyslogIdentifier = "multipassd";
        Restart = "on-failure";
        TimeoutStopSec = 300;
        Type = "simple";

        WorkingDirectory = "/var/lib/multipass";

        StateDirectory = "multipass";
        StateDirectoryMode = "0750";
        CacheDirectory = "multipass";
        CacheDirectoryMode = "0750";
      };
    };
  };
}
