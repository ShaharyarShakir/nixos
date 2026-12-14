{ docker-sbx, fetchurl }:

docker-sbx.overrideAttrs (_: rec {
  version = "0.55.0";
  src = fetchurl {
    url = "https://github.com/docker/sbx-releases/releases/download/v${version}/DockerSandboxes-linux-amd64.tar.gz";
    hash = "sha256-grpQDg2hwTm87wd/FqMYQOBLGaDinjLeULD8jlX87AQ=";
  };
})
