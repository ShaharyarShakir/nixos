{ config, pkgs, ... }:

{
  # Boot
  boot.loader.systemd-boot.enable = true;
  boot.loader.efi.canTouchEfiVariables = true;
  boot.loader.systemd-boot.configurationLimit = 5;

  nix.gc = {
    automatic = true;
    dates = "weekly";
    options = "--delete-older-than 7d";
  };

  # Host
  networking.hostName = "nixos";

  # Local Omni lab names
  networking.hosts = {
    "10.221.146.1" = [
      "omni.internal"
      "auth.internal"
    ];
  };

  # Networking
  networking.networkmanager.enable = true;
  networking.nftables.enable = true;
  # Locale / timezone
  time.timeZone = "Asia/Karachi";

  i18n.defaultLocale = "en_US.UTF-8";

  i18n.extraLocaleSettings = {
    LC_ADDRESS = "en_US.UTF-8";
    LC_IDENTIFICATION = "en_US.UTF-8";
    LC_MEASUREMENT = "en_US.UTF-8";
    LC_MONETARY = "en_US.UTF-8";
    LC_NAME = "en_US.UTF-8";
    LC_NUMERIC = "en_US.UTF-8";
    LC_PAPER = "en_US.UTF-8";
    LC_TELEPHONE = "en_US.UTF-8";
    LC_TIME = "en_US.UTF-8";
  };

  # Keyboard
  services.xserver.xkb = {
    layout = "us";
    variant = "";
  };

  # User
  users.users.shaharyar = {
    isNormalUser = true;
    description = "shaharyar";
    extraGroups = [
      "networkmanager"
      "wheel"
      "incus-admin"
      "docker"
    ];
  };

  # zsh shell
  users.users.shaharyar.shell = pkgs.zsh;
  services.udisks2.enable = true;
  programs.zsh.enable = true;

  # nix experiment
  nix.settings = {
    experimental-features = [
      "nix-command"
      "flakes"
    ];

    trusted-users = [
      "root"
      "shaharyar"
    ];
  };

  
  # ssh agent config
  services.openssh.enable = true;

  # Tailscale VPN (log in once after switching: sudo tailscale up)
  services.tailscale.enable = true;
  # Pinned to the official 1.104.7 build (security fix); nixpkgs only has 1.98.10 for now
  services.tailscale.package = pkgs.callPackage ./packages/tailscale.nix { };
  # Lets T3 Code (running as your user) manage Tailscale, e.g. its HTTPS route
  services.tailscale.extraSetFlags = [ "--operator=shaharyar" ];
  programs.ssh.startAgent = true;

   # nix ld
  programs.nix-ld.enable = true;

  # man pages
documentation.dev.enable = true;   # section 2/3 pages from the Linux man-pages project

environment.systemPackages = with pkgs; [
  man-pages          # Linux syscalls and libc (sections 2, 3, 4, 5, 7)
  man-pages-posix    # optional: POSIX versions of the section 3p/1p/0p pages
];
   # bluetooth and pipewire
  hardware.bluetooth.enable = true;
  hardware.bluetooth.powerOnBoot = true;
  services.blueman.enable = true;
  services.pipewire = {
    enable = true;
    pulse.enable = true;
    wireplumber.enable = true;
  };

  # flatpak
  services.flatpak.enable = true; 

  # Allow unfree packages

  # Battery safety: shut down cleanly instead of suspending until the battery
  # dies (a dead battery also loses the clock). Must stay ordered:
  # percentageLow > percentageCritical > percentageAction.
  services.upower = {
    enable = true;
    usePercentageForPolicy = true;
    percentageLow = 20;
    percentageCritical = 12;
    percentageAction = 10;
    criticalPowerAction = "PowerOff";
  };

  # Battery health (ThinkPad L13): on AC, start charging below 90% and stop at 95%.
  # Applied at boot and again after every resume, as firmware may reset them.
  systemd.services.battery-charge-limits = {
    description = "Set battery charge thresholds";
    wantedBy = [ "multi-user.target" "post-resume.target" ];
    after = [ "post-resume.target" ];
    serviceConfig.Type = "oneshot";
    script = ''
      bat=/sys/class/power_supply/BAT0
      [ -w $bat/charge_control_end_threshold ] || exit 0
      # Raise the stop level first so start never exceeds it.
      echo 95 > $bat/charge_control_end_threshold
      echo 90 > $bat/charge_control_start_threshold
    '';
  };

  nixpkgs.config.allowUnfree = true;
  networking.firewall.enable = false;

  # NixOS version this configuration was originally created against.
  system.stateVersion = "26.05";
}
