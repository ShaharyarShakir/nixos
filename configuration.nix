{ config, pkgs, ... }:

{
  imports = [
    ./hardware-configuration.nix
    ./core.nix
    ./desktop.nix
    ./programs.nix
    ./containers.nix
    ./development.nix
    ./virtualization.nix
    ./nix-ld.nix
    ./swap.nix
    ./modules/housekeeping.nix
  ];
}
