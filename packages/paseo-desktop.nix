{ lib, stdenv, fetchurl, dpkg, autoPatchelfHook, makeWrapper
, alsa-lib, at-spi2-atk, at-spi2-core, atk, cairo, cups, dbus, expat, glib
, gtk3, libdrm, libgbm, libnotify, libsecret, libuuid, libxkbcommon, nspr, nss
, pango, systemd, libx11, libxcomposite, libxdamage, libxext, libxfixes
, libxrandr, libxcb, libxtst, libxscrnsaver, libGL, vulkan-loader, xdg-utils
, libpulseaudio, libglvnd }:

stdenv.mkDerivation rec {
  pname = "paseo-desktop";
  version = "0.20.1";

  src = fetchurl {
    url = "https://github.com/getpaseo/paseo/releases/download/v${version}/Paseo-${version}-amd64.deb";
    hash = "sha256-lF2Z3iJlRxY/hQ00NrSrtdNuv7okE6i/Jy9nw8oudjE=";
  };

  nativeBuildInputs = [ dpkg autoPatchelfHook makeWrapper ];
  buildInputs = [
    alsa-lib at-spi2-atk at-spi2-core atk cairo cups dbus expat glib gtk3
    libdrm libgbm libnotify libsecret libuuid libxkbcommon nspr nss pango
    systemd libx11 libxcomposite libxdamage libxext libxfixes libxrandr
    libxcb libxtst libxscrnsaver libpulseaudio libglvnd stdenv.cc.cc.lib
  ];
  runtimeDependencies = [ (lib.getLib systemd) libGL vulkan-loader libnotify libsecret ];

  unpackPhase = "dpkg-deb -x $src .";
  dontBuild = true;
  dontStrip = true;

  installPhase = ''
    runHook preInstall
    mkdir -p $out/lib $out/bin $out/share
    cp -r opt/Paseo $out/lib/Paseo
    cp -r usr/share/. $out/share/
    # musl prebuilds and the setuid sandbox helper are unusable from the store
    find $out/lib/Paseo -name '*musl*' -delete
    rm -f $out/lib/Paseo/chrome-sandbox

    makeWrapper $out/lib/Paseo/Paseo.bin $out/bin/paseo-desktop \
      --prefix PATH : ${lib.makeBinPath [ xdg-utils ]}

    substituteInPlace $out/share/applications/Paseo.desktop \
      --replace-fail "Exec=/opt/Paseo/Paseo" "Exec=$out/bin/paseo-desktop"

    runHook postInstall
  '';

  meta = {
    description = "Paseo desktop app: one interface for many coding agents";
    homepage = "https://paseo.sh";
    license = lib.licenses.unfree; # upstream license not machine-readable; verify
    platforms = [ "x86_64-linux" ];
    mainProgram = "paseo-desktop";
  };
}
