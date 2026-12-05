{
  appimageTools,
  fetchurl,
}:

let
  pname = "openidea";
  version = "0.1.57";

  src = fetchurl {
    url = "https://github.com/l0ng-ai/openidea/releases/download/v${version}/OpenIDEA_${version}_amd64.AppImage";
    hash = "sha256-7hZsLh39zX/rzMG4KcMRi9Es6RmRy9e9Rsp/98X71TQ=";
  };

  contents = appimageTools.extractType2 { inherit pname version src; };
in
appimageTools.wrapType2 {
  inherit pname version src;

  extraInstallCommands = ''
    install -Dm444 ${contents}/usr/share/applications/OpenIDEA.desktop \
      $out/share/applications/OpenIDEA.desktop
    cp -r ${contents}/usr/share/icons $out/share/
  '';

  meta = {
    description = "Open-source IDE inspired by IntelliJ IDEA";
    homepage = "https://openidea.sh";
    mainProgram = "openidea";
    platforms = [ "x86_64-linux" ];
  };
}
