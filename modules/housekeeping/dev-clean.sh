# dev-clean [--dry-run] [--days N] [ROOT]
#
# Deletes rebuildable build output (node_modules, Rust target, venvs, ...)
# under ROOT. Safety rules, all of which must hold for a directory to go:
#   - its name matches a known artifact name,
#   - the project file that makes it an artifact sits next to it,
#   - git ignores it (so it can never hold tracked source),
#   - it has not been modified for N days (default 3).
dry=0
days=3
root="$HOME/01__git_repos"
while [ $# -gt 0 ]; do
  case $1 in
    --dry-run) dry=1 ;;
    --days) days=$2; shift ;;
    *) root=$1 ;;
  esac
  shift
done
[ -d "$root" ] || { echo "dev-clean: no such directory: $root" >&2; exit 2; }

is_artifact() { # parent name
  local parent=$1 name=$2
  case $name in
    node_modules) return 0 ;;
    target) [ -f "$parent/Cargo.toml" ] ;;
    .venv | venv) [ -f "$parent/$name/pyvenv.cfg" ] ;;
    .next | .nuxt | .svelte-kit | .turbo | dist) [ -f "$parent/package.json" ] ;;
    build) [ -f "$parent/package.json" ] || [ -f "$parent/CMakeLists.txt" ] ;;
    cmake-build-*) [ -f "$parent/CMakeLists.txt" ] ;;
    .zig-cache | zig-cache | zig-out) [ -f "$parent/build.zig" ] ;;
    *) return 1 ;;
  esac
}

total=0
count=0
while IFS= read -r -d '' dir; do
  parent=$(dirname "$dir")
  name=$(basename "$dir")
  is_artifact "$parent" "$name" || continue
  git -C "$parent" check-ignore -q -- "$name" 2>/dev/null || continue
  size=$(du -sb -- "$dir" 2>/dev/null | cut -f1 || echo 0)
  size=${size:-0}
  total=$((total + size))
  count=$((count + 1))
  printf '%10s  %s\n' "$(numfmt --to=iec "$size")" "$dir"
  if [ "$dry" -eq 0 ]; then
    chmod -R u+w -- "$dir" 2>/dev/null || true
    rm -rf -- "$dir"
  fi
done < <(
  find "$root" \
    \( -type d -name .git -prune \) -o \
    \( -type d \( -name node_modules -o -name target \
       -o -name .venv -o -name venv -o -name .next -o -name .nuxt \
       -o -name .svelte-kit -o -name .turbo -o -name dist -o -name build \
       -o -name 'cmake-build-*' -o -name .zig-cache -o -name zig-cache \
       -o -name zig-out \) -prune -mtime "+$days" -print0 \) 2>/dev/null
)

if [ "$dry" -eq 1 ]; then verb="would free"; else verb="freed"; fi
echo "dev-clean: $count directories, $verb $(numfmt --to=iec "$total")"
