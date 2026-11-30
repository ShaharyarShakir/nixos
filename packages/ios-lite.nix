{
  writeShellApplication,
  fetchurl,
  appimage-run,
  python3,
  curl,
  cacert,
}:

let
  version = "0.7.5";
  appimage = fetchurl {
    url = "https://github.com/x86sim/x86sim/releases/download/v${version}/x86sim-${version}-x86_64.AppImage";
    sha256 = "958a6bc4865d8b9a694d32d6c1a5ccd4fad65083f5f73edacd19f2bf350e25a0";
  };
in
writeShellApplication {
  name = "ios-lite";
  runtimeInputs = [
    appimage-run
    python3
    curl
  ];
  # ios-lite          start the iPhone and open it in the browser
  # ios-lite stop     shut it down
  # ios-lite <cmd>    any x86sim command, e.g. ios-lite install MyApp.app
  text = ''
    export SSL_CERT_FILE=${cacert}/etc/ssl/certs/ca-bundle.crt
    root="$HOME/.local/share/x86sim"
    # appimage-run cannot start from inside /etc
    case "$PWD" in /etc | /etc/*) cd "$HOME" ;; esac
    sim() { appimage-run ${appimage} "$@"; }

    case "''${1:-start}" in
      start)
        # First run only: iOS from Apple (about 8 GB, needs 45 GB free)
        [ -d "$root/runtimes/ios-27.2-24B8117-arm64" ] || sim x86sim runtime fetch 24B8117
        if [ ! -d "$root/var/device-a64-lite" ]; then
          sim x86sim device create --model "iPhone SE (3rd generation)" lite
          # CPU rendering: the display froze on Intel UHD graphics
          sim x86sim gpu lite set cpu
        fi
        sim aot --device lite sim start
        sim x86sim --phone lite wait home 900
        sim x86sim serve --bg --listen 127.0.0.1 --open
        ;;
      stop)
        sim x86sim serve stop || true
        sim aot --device lite sim stop
        ;;
      *)
        sim x86sim --phone lite "$@"
        ;;
    esac
  '';
}
