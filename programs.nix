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
    blender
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
  ];

}
