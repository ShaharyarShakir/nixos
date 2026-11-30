{ pkgs, inputs, ... }:

let
  android-lite = inputs.self.packages.${pkgs.system}.android-lite;
  sdk = "${android-lite.sdk}/libexec/android-sdk";
in
{
  environment.systemPackages = [ android-lite ];

  # Expo, React Native and Flutter look for the emulator inside
  # $ANDROID_HOME (~/Android, set in home/shell/zsh.nix)
  home-manager.users.shaharyar.home.file = {
    "Android/system-images".source = "${sdk}/system-images";
    "Android/emulator/emulator".source = pkgs.writeShellScript "emulator" ''
      export QT_QPA_PLATFORM=xcb
      exec ${sdk}/emulator/emulator "$@"
    '';
  };
}
