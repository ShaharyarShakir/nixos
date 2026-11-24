{
  lib,
  appimageTools,
  fetchurl,
}:

let
  pname = "zenith";
  version = "0.2.17";

  src = fetchurl {
    url = "https://github.com/glitchthekillah/Zenith/releases/download/v${version}/Zenith_${version}_amd64.AppImage";
    hash = "sha256-U5ODZ5dUlS3r001cY3wd392TP2vbWToUof7J8agEC4w=";
  };

  extracted = appimageTools.extract { inherit pname version src; };
in
appimageTools.wrapType2 {
  inherit pname version src;

  # Video plays through GStreamer; libav lets HEVC play without server transcoding.
  extraPkgs = pkgs: [
    pkgs.gst_all_1.gstreamer
    pkgs.gst_all_1.gst-plugins-base
    pkgs.gst_all_1.gst-plugins-good
    pkgs.gst_all_1.gst-plugins-bad
    pkgs.gst_all_1.gst-libav
    pkgs.gst_all_1.gst-vaapi
  ];

  extraInstallCommands = ''
    for f in ${extracted}/*.desktop; do
      install -Dm444 "$f" "$out/share/applications/${pname}.desktop"
    done
    substituteInPlace $out/share/applications/${pname}.desktop \
      --replace-quiet 'Exec=AppRun' 'Exec=${pname}' \
      --replace-quiet 'Exec=zenith' 'Exec=${pname}'
    if [ -d ${extracted}/usr/share/icons ]; then
      mkdir -p $out/share
      cp -r ${extracted}/usr/share/icons $out/share/
    fi
  '';

  meta = {
    description = "Desktop app for Jellyfin, Kavita and Seerr";
    homepage = "https://github.com/glitchthekillah/Zenith";
    mainProgram = pname;
    platforms = [ "x86_64-linux" ];
  };
}
