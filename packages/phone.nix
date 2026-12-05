{
  writeShellApplication,
  scrcpy,
  tailscale,
  coreutils,
}:

writeShellApplication {
  name = "phone";
  # tailscale is only a fallback: the system's own client comes first
  runtimeInputs = [
    scrcpy
    coreutils
  ];
  text = ''
    PATH="$PATH:${tailscale}/bin"
    # One adb for everything, so versions never fight each other
    export ADB="$HOME/Android/platform-tools/adb"
    ip="$(tailscale ip -4 "''${PHONE_NAME:-z2575}" | head -1)"
    serial="$ip:5555"

    connect() {
      timeout 10 "$ADB" connect "$serial" >/dev/null 2>&1 || true
      [ "$(timeout 10 "$ADB" -s "$serial" get-state 2>/dev/null)" = device ]
    }
    need_phone() {
      connect && return
      echo "Phone not reachable. Check Tailscale on the phone." >&2
      echo "After a phone restart: plug in the cable and run 'phone usb'." >&2
      exit 1
    }

    case "''${1:-expo}" in
      expo)
        need_phone
        [ $# -gt 0 ] && shift
        export ANDROID_SERIAL="$serial"
        REACT_NATIVE_PACKAGER_HOSTNAME="$(tailscale ip -4 | head -1)"
        export REACT_NATIVE_PACKAGER_HOSTNAME
        exec npx expo start "$@"
        ;;
      connect) need_phone; echo "Connected to $serial" ;;
      reconnect) connect || true ;; # used by the timer, stays quiet
      screen) need_phone; shift; exec scrcpy -s "$serial" "$@" ;;
      usb) "$ADB" -d tcpip 5555; sleep 5; need_phone; echo "Connected. You can unplug." ;;
      off) need_phone; "$ADB" -s "$serial" usb ;;
      *) echo "usage: phone [expo|connect|screen|usb|off]" >&2; exit 2 ;;
    esac
  '';
}
