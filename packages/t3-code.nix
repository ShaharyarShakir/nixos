{
  lib,
  appimageTools,
  fetchurl,
  tailscale,
}:

let
  pname = "t3-code";
  version = "0.1.16";

  src = fetchurl {
    url = "https://github.com/pingdotgg/t3code/releases/download/v${version}/T3-Code-x86_64.AppImage";
    hash = "sha256-oqwwCLMzUkfsCX0+CdCMr0POcYf9QPRvkw8NTkMTyN4=";
  };

  extracted = appimageTools.extract { inherit pname version src; };
in
appimageTools.wrapType2 {
  inherit pname version src;

  # T3 Code calls the tailscale CLI for its Tailscale HTTPS route
  extraPkgs = _: [ tailscale ];

  # The desktop app gets its own home so it never collides with the
  # background server (modules/t3-code.nix), which owns ~/.t3
  extraPreBwrapCmds = ''
    export T3CODE_HOME="$HOME/.t3-desktop"
  '';

  # The server runs the CLI bundled in the extracted AppImage
  passthru = { inherit extracted; };

  extraInstallCommands = ''
    for f in ${extracted}/*.desktop; do
      install -Dm444 "$f" "$out/share/applications/${pname}.desktop"
    done
    substituteInPlace $out/share/applications/${pname}.desktop \
      --replace-quiet 'Exec=AppRun' 'Exec=${pname}'
    if [ -d ${extracted}/usr/share/icons ]; then
      mkdir -p $out/share
      cp -r ${extracted}/usr/share/icons $out/share/
    fi
  '';

  meta = {
    description = "T3 Code, a minimal web GUI for coding agents";
    homepage = "https://github.com/pingdotgg/t3code";
    mainProgram = pname;
    platforms = [ "x86_64-linux" ];
  };
}
