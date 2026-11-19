{ config, pkgs, lib, ... }:

{
  # ==========================================================================
  # SHARED MEDIA GROUP
  # ==========================================================================
  users.groups.media = {};

  users.users.jellyfin.extraGroups = [ "media" ];
  users.users.shaharyar.extraGroups = [ "media" ];

  # ==========================================================================
  # MEDIA DIRECTORY STRUCTURE
  # ==========================================================================
  systemd.tmpfiles.rules = [
    "d /srv/media 2775 root media -"
    "d /srv/media/library 2775 root media -"
    "d /srv/media/library/movies 2775 root media -"
    "d /srv/media/library/tv 2775 root media -"
    "d /srv/media/library/anime 2775 root media -"
    "d /srv/media/downloads 2775 root media -"
    "d /srv/media/downloads/complete 2775 root media -"
    "d /srv/media/downloads/incomplete 2775 root media -"
  ];

  # ==========================================================================
  # JELLYFIN
  # ==========================================================================
  services.jellyfin = {
    enable = true;
    openFirewall = false;
  };

  # ==========================================================================
  # FIREWALL
  # ==========================================================================
  networking.firewall = {
    allowedTCPPorts = [ 51413 ];
    allowedUDPPorts = [ 51413 ];
  };

  # ==========================================================================
  # QBITTORRENT DOWNLOAD CLIENT
  # ==========================================================================
  services.qbittorrent = {
    enable = true;

    # Run as a dedicated system user, sharing the media group.
    user = "qbittorrent";
    group = "media";

    webuiPort = 8080;
    torrentingPort = 51413;
    openFirewall = false;
  };

  # ==========================================================================
  # PROWLARR INDEXER MANAGER
  # ==========================================================================
  services.prowlarr = {
    enable = true;
    openFirewall = false;
  };

  # ==========================================================================
  # FLARESOLVERR (Cloudflare bypass for Prowlarr)
  # ==========================================================================
  services.flaresolverr = {
    enable = true;
    openFirewall = false;
  };

  # ==========================================================================
  # SONARR - TV SHOWS AND ANIME MANAGEMENT
  # ==========================================================================
  services.sonarr = {
    enable = true;
    openFirewall = false;

    user = "sonarr";
    group = "media";
  };

  # ==========================================================================
  # RADARR - MOVIE MANAGEMENT
  # ==========================================================================
  services.radarr = {
    enable = true;
    openFirewall = false;

    user = "radarr";
    group = "media";
  };

  # ==========================================================================
  # SHOKO ANIME METADATA SERVER
  # ==========================================================================
  services.shoko = {
    enable = true;
    openFirewall = false;
  };

  # ==========================================================================
  # SEERR DISCOVERY AND REQUEST INTERFACE
  # ==========================================================================
  services.seerr = {
    enable = true;
  };

  # ==========================================================================
  # BAZARR - AUTOMATIC SUBTITLE MANAGEMENT
  # ==========================================================================
  services.bazarr = {
    enable = true;
    group = "media";
    openFirewall = false;
  };

  # ==========================================================================
  # SHARED SERVICE UMASK
  # ==========================================================================
  systemd.services = {
    shoko.serviceConfig = {
      SupplementaryGroups = [ "media" ];
      UMask = "0002";
    };

    qbittorrent.serviceConfig.UMask = lib.mkForce "0002";
    sonarr.serviceConfig.UMask = lib.mkForce "0002";
    radarr.serviceConfig.UMask = lib.mkForce "0002";
    bazarr.serviceConfig.UMask = "0002";
  };
}
