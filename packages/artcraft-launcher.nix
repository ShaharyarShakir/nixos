{ lib, stdenv, fetchurl, dpkg, autoPatchelfHook, makeWrapper
, libxkbcommon, wayland, libx11, libxcb, libxcursor, libxi, vulkan-loader
, libGL, libglvnd, openssl, xdg-utils }:

# ArtCraft Launcher: official Linux .deb from github.com/storytold/craft-launcher.
# Update with: /etc/nixos/packages/update-artcraft-launcher.sh
stdenv.mkDerivation rec {
  pname = "artcraft-launcher";
  version = "0.20.7";

  src = fetchurl {
    url = "https://github.com/storytold/craft-launcher/releases/download/v${version}/artcraft-launcher-${version}-linux-x86_64.deb";
    hash = "sha256-CRWHhUwb81Tnml/LLGskJkUdPmHY+VIqBeHtSB0gJo8=";
  };

  nativeBuildInputs = [ dpkg autoPatchelfHook makeWrapper ];
  buildInputs = [ stdenv.cc.cc.lib ];
  runtimeDependencies = [
    libxkbcommon wayland libx11 libxcb libxcursor libxi vulkan-loader
    libGL libglvnd openssl
  ];

  unpackPhase = "dpkg-deb --fsys-tarfile $src | tar -x --no-same-permissions --no-same-owner";
  dontBuild = true;

  installPhase = ''
    runHook preInstall
    mkdir -p $out
    cp -r usr/bin usr/share $out/
    wrapProgram $out/bin/artcraft-launcher \
      --prefix PATH : ${lib.makeBinPath [ xdg-utils ]}
    runHook postInstall
  '';

  meta = {
    description = "ArtCraft Launcher: install, update and launch the Craft App Suite";
    homepage = "https://github.com/storytold/craft-launcher";
    license = with lib.licenses; [ mit asl20 ];
    platforms = [ "x86_64-linux" ];
    mainProgram = "artcraft-launcher";
  };
}
