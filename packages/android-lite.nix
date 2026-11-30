{
  androidenv,
  writeShellApplication,
  symlinkJoin,
  makeDesktopItem,
}:

let
  api = "34";
  image = "system-images;android-${api};default;x86_64";

  # Plain Android (no Google apps), emulator and adb only: no Android Studio
  sdk =
    (androidenv.composeAndroidPackages {
      platformVersions = [ api ];
      includeEmulator = true;
      includeSystemImages = true;
      systemImageTypes = [ "default" ];
      abiVersions = [ "x86_64" ];
    }).androidsdk;

  launcher = writeShellApplication {
    name = "android-lite";
    text = ''
      export ANDROID_HOME=${sdk}/libexec/android-sdk
      export ANDROID_SDK_ROOT=$ANDROID_HOME
      export ANDROID_USER_HOME="$HOME/.android"
      export ANDROID_AVD_HOME="$ANDROID_USER_HOME/avd"
      export QT_QPA_PLATFORM=xcb

      avd="$ANDROID_AVD_HOME/lite.avd"
      if [ ! -f "$avd/config.ini" ]; then
        mkdir -p "$ANDROID_AVD_HOME"
        echo no | ${sdk}/bin/avdmanager create avd -n lite -k '${image}' -d pixel_4a
        # Later keys win, so drop the defaults before setting ours
        sed -i -E '/^(hw\.ramSize|hw\.cpu\.ncore|hw\.keyboard|hw\.gpu\.enabled|hw\.gpu\.mode|disk\.dataPartition\.size)[ =]/d' "$avd/config.ini"
        printf '%s\n' hw.ramSize=2048 hw.cpu.ncore=4 hw.keyboard=yes \
          hw.gpu.enabled=yes hw.gpu.mode=host disk.dataPartition.size=6G >> "$avd/config.ini"
      fi

      exec "$ANDROID_HOME/emulator/emulator" -avd lite "$@"
    '';
  };

  desktop = makeDesktopItem {
    name = "android-lite";
    desktopName = "Android Lite";
    exec = "android-lite";
    icon = "phone";
    categories = [ "Development" ];
  };
in
symlinkJoin {
  name = "android-lite";
  passthru = { inherit sdk; };
  paths = [
    launcher
    desktop
  ];
  # adb, for installing apps
  postBuild = "ln -s ${sdk}/libexec/android-sdk/platform-tools/adb $out/bin/adb";
}
