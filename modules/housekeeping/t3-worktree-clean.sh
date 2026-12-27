# t3-worktree-clean [--dry-run] [--days N]
#
# Removes T3 Code worktrees that are safe to lose, using `git worktree remove`
# (git itself refuses anything that is not clean). A worktree is removed only if:
#   - nothing is running inside it,
#   - it has no uncommitted or untracked changes,
#   - every commit on its HEAD is already on a remote branch,
#   - neither its checkout nor its HEAD commit changed in the last N days (default 7).
# Branches are never deleted, so the work can be checked out again.
dry=0
days=7
while [ $# -gt 0 ]; do
  case $1 in
    --dry-run) dry=1 ;;
    --days) days=$2; shift ;;
    *) echo "usage: t3-worktree-clean [--dry-run] [--days N]" >&2; exit 2 ;;
  esac
  shift
done

root="${T3CODE_HOME:-$HOME/.t3}/worktrees"
[ -d "$root" ] || { echo "t3-worktree-clean: nothing to do ($root missing)"; exit 0; }

inuse=$( { ls -l /proc/[0-9]*/cwd 2>/dev/null || true; } | { grep -oE "$root/[^ ]+" || true; } | sort -u)
now=$(date +%s)
cutoff=$((now - days * 86400))
removed=0
kept=0
freed=0

for p in "$root"/*/*; do
  [ -e "$p/.git" ] || continue
  d=${p#"$root"/}
  keep() { echo "keep ($1) $d"; kept=$((kept + 1)); }

  if printf '%s\n' "$inuse" | grep -qF "$p"; then keep "in use"; continue; fi
  if [ -n "$(git -C "$p" status --porcelain 2>/dev/null)" ]; then keep "uncommitted changes"; continue; fi
  ahead=$(git -C "$p" log HEAD --not --remotes --oneline 2>/dev/null | wc -l)
  if [ "$ahead" -ne 0 ]; then keep "$ahead commits not on any remote"; continue; fi

  gitdir=$(git -C "$p" rev-parse --absolute-git-dir)
  idx_time=$(stat -c %Y "$gitdir/index" 2>/dev/null || echo 0)
  head_time=$(git -C "$p" log -1 --format=%ct 2>/dev/null || echo 0)
  if [ "$idx_time" -gt "$cutoff" ] || [ "$head_time" -gt "$cutoff" ]; then keep "changed in the last $days days"; continue; fi

  size=$(du -sk "$p" 2>/dev/null | cut -f1)
  common=$(git -C "$p" rev-parse --git-common-dir)
  case $common in /*) ;; *) common="$p/$common" ;; esac
  if [ "$dry" -eq 1 ]; then
    echo "would remove $d ($((size / 1024)) MB)"
    removed=$((removed + 1)); freed=$((freed + size))
  elif git --git-dir="$common" worktree remove "$p" 2>/dev/null; then
    echo "removed $d ($((size / 1024)) MB)"
    removed=$((removed + 1)); freed=$((freed + size))
  else
    keep "git refused to remove it"
  fi
done

# Drop project folders that are now empty.
find "$root" -mindepth 1 -maxdepth 1 -type d -empty -delete 2>/dev/null || true
echo "t3-worktree-clean: removed=$removed kept=$kept freed=$((freed / 1024)) MB$([ "$dry" -eq 1 ] && echo ' (dry run)')"
