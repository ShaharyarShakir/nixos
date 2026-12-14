#!/usr/bin/env bash
# Bump packages/artcraft-launcher.nix to the newest storytold/craft-launcher release.
set -euo pipefail
cd "$(dirname "$0")"
json=$(curl -fsS https://api.github.com/repos/storytold/craft-launcher/releases/latest)
tag=$(printf '%s\n' "$json" | grep '"tag_name"' | head -n1 | cut -d'"' -f4)
new=${tag#v}
cur=$(grep -m1 'version = ' artcraft-launcher.nix | cut -d'"' -f2)
if [ "$new" = "$cur" ]; then echo "artcraft-launcher already at $cur"; exit 0; fi
url="https://github.com/storytold/craft-launcher/releases/download/${tag}/artcraft-launcher-${new}-linux-x86_64.deb"
hash=$(nix store prefetch-file --json "$url" | grep -o '"hash":"[^"]*"' | cut -d'"' -f4)
sed -i "s|version = \"$cur\";|version = \"$new\";|; s|hash = \"sha256-[^\"]*\";|hash = \"$hash\";|" artcraft-launcher.nix
echo "artcraft-launcher $cur -> $new ($hash)"
echo "Now run: sudo nixos-rebuild switch --flake /etc/nixos#nixos"
