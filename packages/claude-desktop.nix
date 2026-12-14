{ lib, stdenv, fetchurl, dpkg, autoPatchelfHook, makeWrapper, wrapGAppsHook3
, alsa-lib, at-spi2-atk, at-spi2-core, atk, cairo, cups, dbus, expat, glib
, gtk3, libdrm, libgbm, libnotify, libsecret, libuuid, libxkbcommon, nspr, nss
, pango, pipewire, systemd, libx11, libxcomposite, libxdamage, libxext
, libxfixes, libxrandr, libxcb, libxtst, libappindicator-gtk3, libayatana-appindicator
, libGL, vulkan-loader, xdg-utils, xdg-desktop-portal, bubblewrap, socat
, openssh, qemu_kvm, cacert, libseccomp, libcap_ng, libpulseaudio, libglvnd }:

let
  version = "18.35363.2";
in
stdenv.mkDerivation {
  pname = "claude-desktop";
  inherit version;

  src = fetchurl {
    url = "https://downloads.claude.ai/claude-desktop/apt/stable/pool/main/c/claude-desktop/claude-desktop_${version}_amd64.deb";
    hash = "sha256-Uk8SNfPVtJvNc1FWne91xXRBVdgdtPHC0FxC6U9A6kA=";
  };

  nativeBuildInputs = [ dpkg autoPatchelfHook makeWrapper wrapGAppsHook3 ];
  dontWrapGApps = true; # wrapped manually below

  buildInputs = [
    alsa-lib at-spi2-atk at-spi2-core atk cairo cups dbus expat glib gtk3
    libdrm libgbm libnotify libsecret libuuid libxkbcommon nspr nss pango
    pipewire systemd libx11 libxcomposite libxdamage libxext libxfixes
    libxrandr libxcb libxtst libpulseaudio libglvnd libseccomp libcap_ng stdenv.cc.cc.lib
  ];

  runtimeDependencies = [
    (lib.getLib systemd) libGL vulkan-loader libayatana-appindicator libappindicator-gtk3
    libnotify libsecret pipewire libpulseaudio
  ];

  unpackPhase = "dpkg-deb --fsys-tarfile $src | tar -x --no-same-permissions --no-same-owner";
  dontBuild = true;
  dontStrip = true;

  installPhase = ''
    runHook preInstall
    mkdir -p $out/lib $out/bin $out/share
    cp -r usr/lib/claude-desktop $out/lib/claude-desktop
    cp -r usr/share/applications usr/share/icons usr/share/pixmaps $out/share/ 2>/dev/null || true

    # setuid sandbox helper cannot work from the store; Chromium falls back to user namespaces
    rm -f $out/lib/claude-desktop/chrome-sandbox

    makeWrapper $out/lib/claude-desktop/claude-desktop $out/bin/claude-desktop \
      "''${gappsWrapperArgs[@]}" \
      --prefix PATH : ${lib.makeBinPath [ xdg-utils bubblewrap socat openssh qemu_kvm ]} \
      --set-default SSL_CERT_FILE ${cacert}/etc/ssl/certs/ca-bundle.crt

    substituteInPlace $out/share/applications/com.anthropic.Claude.desktop \
      --replace-fail "Exec=claude-desktop" "Exec=$out/bin/claude-desktop"
    runHook postInstall
  '';

  meta = {
    description = "Claude Desktop (official Anthropic Debian build, repackaged)";
    homepage = "https://claude.ai";
    license = lib.licenses.unfree;
    platforms = [ "x86_64-linux" ];
    mainProgram = "claude-desktop";
  };
}
