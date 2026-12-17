#!/usr/bin/env python3
"""Add the nowfile hooks to a project's .claude/settings.local.json.

Usage:  python3 add_hooks.py <NOW.md path> <project folder>

install.sh calls this for `install.sh --hooks <NOW.md> <project>`.

What it does, and what it never does:
- Creates .claude/settings.local.json if it doesn't exist.
- Keeps every other setting and every other hook in the file.
- Replaces older nowfile hooks (any session_start.py or stop_check.py
  command), so running it again only updates the NOW.md path.
- Changes nothing if the file already has exactly these hooks.
- Makes a backup before changing a file, in ~/.cache/nowfile/backups/
  (outside the project, so a backup can't end up in a commit).
- Stops without changing anything if the file isn't valid JSON.
- Warns if the file isn't git-ignored: it holds your local paths.
Exit code: 0 when done or nothing to do, 1 on an error.
"""

import json
import os
import shutil
import subprocess
import sys
import time

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
BACKUP_DIR = os.path.expanduser("~/.cache/nowfile/backups")
EVENTS = {
    "SessionStart": ("session_start.py", "startup|resume|clear|compact"),
    "Stop": ("stop_check.py", None),
}


def hook_group(script, matcher, now_path):
    command = f'python3 "{os.path.join(ROOT, "hooks", script)}" "{now_path}"'
    group = {"hooks": [{"type": "command", "command": command, "timeout": 10}]}
    if matcher:
        group = {"matcher": matcher, **group}
    return group


def without_nowfile(groups, script):
    """Drop older nowfile hook commands; drop groups left with no hooks."""
    kept = []
    for group in groups if isinstance(groups, list) else []:
        if not isinstance(group, dict):
            kept.append(group)
            continue
        hooks = [h for h in group.get("hooks") or []
                 if not (isinstance(h, dict) and script in str(h.get("command", "")))]
        if hooks:
            kept.append({**group, "hooks": hooks})
    return kept


def merge(settings, now_path):
    result = json.loads(json.dumps(settings))  # deep copy
    hooks = result.get("hooks")
    if not isinstance(hooks, dict):
        hooks = {}
    for event, (script, matcher) in EVENTS.items():
        hooks[event] = without_nowfile(hooks.get(event), script) + \
            [hook_group(script, matcher, now_path)]
    result["hooks"] = hooks
    return result


def is_git_ignored(project, path):
    try:
        inside = subprocess.run(["git", "-C", project, "rev-parse", "--is-inside-work-tree"],
                                capture_output=True, text=True, timeout=5)
        if inside.returncode != 0:
            return None  # not a git repo: nothing to warn about
        out = subprocess.run(["git", "-C", project, "check-ignore", "-q", path],
                             capture_output=True, timeout=5)
        return out.returncode == 0
    except Exception:
        return None


def main(argv):
    if len(argv) != 3:
        print("usage: add_hooks.py <NOW.md path> <project folder>", file=sys.stderr)
        return 1
    now_path = os.path.abspath(os.path.expanduser(argv[1]))
    project = os.path.abspath(os.path.expanduser(argv[2]))
    if not os.path.isdir(project):
        print(f"nowfile: project folder not found: {project}", file=sys.stderr)
        return 1

    settings_path = os.path.join(project, ".claude", "settings.local.json")
    settings = {}
    if os.path.exists(settings_path):
        try:
            with open(settings_path, encoding="utf-8") as f:
                settings = json.load(f)
        except ValueError as e:
            print(f"nowfile: {settings_path} isn't valid JSON ({e}). "
                  "Nothing changed. Fix the file and run again.", file=sys.stderr)
            return 1
        if not isinstance(settings, dict):
            print(f"nowfile: {settings_path} isn't a JSON object. Nothing changed.",
                  file=sys.stderr)
            return 1

    new = merge(settings, now_path)
    if os.path.exists(settings_path) and new == settings:
        print(f"nowfile: hooks already set up in {settings_path}. Nothing changed.")
        return 0

    os.makedirs(os.path.dirname(settings_path), exist_ok=True)
    if os.path.exists(settings_path):
        os.makedirs(BACKUP_DIR, exist_ok=True)
        name = os.path.basename(project) or "project"
        backup = os.path.join(BACKUP_DIR, f"{name}-settings.local.json."
                              f"{time.strftime('%Y%m%d-%H%M%S')}")
        shutil.copy2(settings_path, backup)
        print(f"nowfile: backup saved as {backup}")
    text = json.dumps(new, indent=2, ensure_ascii=False) + "\n"
    json.loads(text)  # check before writing
    tmp = settings_path + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        f.write(text)
    os.replace(tmp, settings_path)
    print(f"nowfile: added the SessionStart and Stop hooks to {settings_path}")
    print(f"nowfile: NOW.md for this project: {now_path}")

    if is_git_ignored(project, settings_path) is False:
        print("nowfile: warning: .claude/settings.local.json isn't git-ignored here. "
              "It holds local paths, so add it to .gitignore or .git/info/exclude.")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
