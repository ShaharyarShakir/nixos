{
  lib,
  stdenv,
  fetchurl,
  autoPatchelfHook,
  libxcb,
  libxkbcommon,
  wayland,
  vulkan-loader,
  libGL,
  fontconfig,
  freetype,
}:

stdenv.mkDerivation rec {
  pname = "herdr-app";
  version = "0.1.20";

  src = fetchurl {
    url = "https://releases.herdr.dev/app/${version}/herdr-app-linux-x86_64.tar.gz";
    sha256 = "d52ba97b72b319e0457bccf97489cbea5b636fdbfbf8e50732fb7d17c2bcd2d4";
  };

  sourceRoot = "herdr-app";

  nativeBuildInputs = [ autoPatchelfHook ];
  buildInputs = [
    stdenv.cc.cc.lib
    libxcb
    libxkbcommon
    fontconfig
    freetype
  ];
  # Loaded with dlopen at run time, so not visible to autoPatchelf.
  runtimeDependencies = [
    wayland
    vulkan-loader
    libGL
    libxkbcommon
  ];

  installPhase = ''
    runHook preInstall
    install -Dm755 herdr-app $out/bin/herdr-app
    install -Dm444 herdr-app.svg $out/share/icons/hicolor/scalable/apps/herdr-app.svg
    install -Dm444 LICENSE THIRD-PARTY-NOTICES -t $out/share/licenses/herdr-app
    mkdir -p $out/share/applications
    cat > $out/share/applications/herdr-app.desktop <<DESKTOP
    [Desktop Entry]
    Type=Application
    Name=Herdr
    Comment=Terminals and coding agents that keep running
    Exec=$out/bin/herdr-app
    Icon=herdr-app
    Terminal=false
    Categories=Development;
    StartupWMClass=herdr-app
    DESKTOP
    runHook postInstall
  '';

  meta = {
    description = "Desktop app for terminals and coding agents";
    homepage = "https://herdr.dev";
    license = lib.licenses.asl20;
    mainProgram = "herdr-app";
    platforms = [ "x86_64-linux" ];
  };
}
