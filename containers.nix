{ config, pkgs, ... }:
{
  virtualisation.incus.enable = true;
  virtualisation.docker.enable = true;
  virtualisation.kiri.enable = true;
  systemd.services.incus.environment.INCUS_UI = "${pkgs.incus-ui-canonical}";

  users.users.shaharyar.extraGroups = [ "kiri" ];
}
