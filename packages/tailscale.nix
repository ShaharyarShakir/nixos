{
  lib,
  stdenvNoCC,
  fetchurl,
  makeWrapper,
  iproute2,
  iptables,
  shadow,
  getent,
  procps,
}:

# Official prebuilt Tailscale binaries (static Go builds), used because nixpkgs
# lagged behind the 1.104.7 security release. Remove this file and the
# services.tailscale.package line in core.nix once nixpkgs ships >= 1.104.7.
stdenvNoCC.mkDerivation rec {
  pname = "tailscale";
  version = "1.104.7";

  src = fetchurl {
    url = "https://pkgs.tailscale.com/stable/tailscale_${version}_amd64.tgz";
    hash = "sha256-5WaT/3SmTyWRt+gZwoBjWhAKrh3fsO8Fj80FK3zY0Ww=";
  };

  nativeBuildInputs = [ makeWrapper ];

  dontConfigure = true;
  dontBuild = true;

  installPhase = ''
    runHook preInstall
    install -Dm755 tailscale $out/bin/tailscale
    install -Dm755 tailscaled $out/libexec/tailscaled
    # tailscaled shells out to these; same PATH the nixpkgs package provides
    makeWrapper $out/libexec/tailscaled $out/bin/tailscaled \
      --prefix PATH : ${
        lib.makeBinPath [
          iproute2
          iptables
          shadow
          getent
          procps
        ]
      }

    # The NixOS tailscale module layers its settings on top of the package's
    # unit file, so the package must ship one (same edits nixpkgs makes).
    install -Dm644 systemd/tailscaled.service $out/lib/systemd/system/tailscaled.service
    substituteInPlace $out/lib/systemd/system/tailscaled.service \
      --replace-fail /usr/sbin/tailscaled $out/bin/tailscaled \
      --replace-fail EnvironmentFile=/etc/default/tailscaled ""
    runHook postInstall
  '';

  meta = {
    description = "Tailscale VPN client (official static binaries)";
    homepage = "https://tailscale.com";
    mainProgram = "tailscale";
    platforms = [ "x86_64-linux" ];
  };
}
