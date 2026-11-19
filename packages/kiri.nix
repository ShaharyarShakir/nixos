{
  lib,
  stdenv,
  fetchurl,
  dpkg,
  autoPatchelfHook,
  wrapGAppsHook3,
  webkitgtk_4_1,
  gtk3,
  glib,
  gdk-pixbuf,
  cairo,
  pango,
  at-spi2-core,
  libsoup_3,
}:

stdenv.mkDerivation rec {
  pname = "kiri";
  version = "0.2.0";

  src =
    let
      sources = {
        x86_64-linux = fetchurl {
          url = "https://download.runkiri.com/kiri_${version}_amd64.deb";
          hash = "sha256-ezaLxvoMsK6fM+Q3ggGAPt51sPaL1YwHxlQmLFPRZrU=";
        };
        aarch64-linux = fetchurl {
          url = "https://download.runkiri.com/kiri_${version}_arm64.deb";
          hash = "sha256-xt2xsvLGFFSL7HCDCQZoebkaSWQLwSIyU8fwOD0/B1Y=";
        };
      };
    in
    sources.${stdenv.hostPlatform.system}
      or (throw "Unsupported system for kiri: ${stdenv.hostPlatform.system}");

  nativeBuildInputs = [
    dpkg
    autoPatchelfHook
    wrapGAppsHook3
  ];

  buildInputs = [
    webkitgtk_4_1
    gtk3
    glib
    gdk-pixbuf
    cairo
    pango
    at-spi2-core
    libsoup_3
    stdenv.cc.cc.lib
  ];

  # Do not wrap the static engine/init/docker CLI binaries with gapps
  dontWrapGApps = true;

  unpackPhase = ''
    runHook preUnpack
    dpkg-deb -x $src .
    runHook postUnpack
  '';

  installPhase = ''
    runHook preInstall

    mkdir -p $out
    cp -r usr/* $out/

    # Fix Exec and Icon lines in desktop file
    if [ -f $out/share/applications/kiri.desktop ]; then
      substituteInPlace $out/share/applications/kiri.desktop \
        --replace-fail "/usr/lib/kiri/kiri-window" "$out/bin/kiri-window" \
        --replace-fail "/usr/share/icons/hicolor/scalable/apps/kiri.svg" "kiri"
    fi

    runHook postInstall
  '';

  postFixup = ''
    # Wrap only the GUI window binary with GSettings / WebKit / GTK environment
    if [ -f $out/lib/kiri/kiri-window ]; then
      wrapGApp "$out/lib/kiri/kiri-window"
      ln -sf $out/lib/kiri/kiri-window $out/bin/kiri-window
    fi
  '';

  meta = with lib; {
    description = "Lightweight, fast container runtime and Docker alternative";
    homepage = "https://runkiri.com/";
    license = licenses.asl20;
    platforms = [
      "x86_64-linux"
      "aarch64-linux"
    ];
    mainProgram = "kiri";
  };
}
