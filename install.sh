#!/bin/bash
# nowfile install (plain files + symlinks).
#
#   ./install.sh                          link the skills into ~/.claude/skills
#   ./install.sh --hooks <NOW.md path>    also print the hook config to add to a
#                                         project's .claude/settings.local.json
#
# It changes nothing else. Remove with: rm ~/.claude/skills/orient

set -eu
ROOT="$(cd "$(dirname "$0")" && pwd)"
SKILLS_DIR="$HOME/.claude/skills"

mkdir -p "$SKILLS_DIR"
for skill in "$ROOT"/skills/*/; do
  name=$(basename "$skill")
  target="$SKILLS_DIR/$name"
  if [ -e "$target" ] && [ ! -L "$target" ]; then
    echo "skip $name: $target exists and is not a symlink (not touching it)"
    continue
  fi
  ln -sfn "${skill%/}" "$target"
  echo "linked $target -> ${skill%/}"
done

if [ "${1:-}" = "--hooks" ]; then
  now="${2:?give the NOW.md path}"
  cat <<EOF

Add this to the project's .claude/settings.local.json under "hooks"
(merge with hooks that are already there):

  "SessionStart": [{"matcher": "startup|resume|clear|compact", "hooks": [
    {"type": "command", "command": "python3 \"$ROOT/hooks/session_start.py\" \"$now\"", "timeout": 10}]}],
  "Stop": [{"hooks": [
    {"type": "command", "command": "python3 \"$ROOT/hooks/stop_check.py\" \"$now\"", "timeout": 10}]}]
EOF
fi
