{ config, pkgs, ... }:

{
  environment.systemPackages = with pkgs; [
    vim
    kitty
    noctalia
    nautilus
    brave
    git
    rofi
    incus-ui-canonical
    sddm-astronaut
    talosctl
    # blender  # ARCHIVED 2026-12-27: uncomment to restore
    vscode
    zed-editor
    godot
    google-chrome
    obs-studio
    vlc
    devenv
    neovim
    cliphist
    wl-clipboard
    wofi
    devbox
    qemu
    OVMF
    appimage-run
    gtk3
    quickemu
    worktrunk
    tmux
    podman-compose
    image-roll
    virtiofsd
    distrobox
    wezterm
    wvkbd
    voxtype
    (pkgs.callPackage ./packages/openidea.nix { })
    (pkgs.callPackage ./packages/herdr-app.nix { })
    (pkgs.callPackage ./packages/docker-sbx.nix { })
    # (pkgs.callPackage ./packages/claude-desktop.nix { })  # ARCHIVED 2026-12-27: uncomment to restore
    (pkgs.callPackage ./packages/paseo-desktop.nix { })
    (pkgs.callPackage ./packages/artcraft-launcher.nix { })
    (pkgs.callPackage ./packages/quickemu-tui { })
  ];


  # Docker Sandboxes: disable usage telemetry.
  environment.sessionVariables.SBX_NO_TELEMETRY = "1";
}
