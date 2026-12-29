#!/usr/bin/env python3
"""SessionStart hook: print one line that points at the project's NOW.md.

Usage (in a hook config):  python3 session_start.py /path/to/NOW.md

The line goes into Claude's context, not onto the user's screen. What it
asks for depends on how the session started (the "source" field):
  - startup, resume, clear: load NOW.md only when the user runs /where-we-left-off
    or asks where things stand, so quick questions stay quick.
  - compact: the session was mid-task, so read NOW.md now, quietly (no
    report, no question), and keep working.

It also records the git HEAD at the first start of a session, so the Stop
hook can tell whether commits were made in this session. A compact or
resume keeps the same session id, and the HEAD saved earlier is kept.
It never blocks a session: every error ends in exit 0.
"""

import json
import os
import subprocess
import sys
import time

STATE_DIR = os.path.expanduser("~/.cache/nowfile/sessions")
KEEP_DAYS = 7


def git_head(cwd):
    try:
        out = subprocess.run(
            ["git", "-C", cwd, "rev-parse", "HEAD"],
            capture_output=True, text=True, timeout=5,
        )
        return out.stdout.strip() if out.returncode == 0 else None
    except Exception:
        return None


def last_updated(path):
    """Return the 'Last updated:' line of NOW.md, or its file date."""
    try:
        with open(path, encoding="utf-8") as f:
            for _, line in zip(range(15), f):
                if line.lower().startswith("last updated"):
                    # "Last updated: 2026-12-16 14:20 (session). More text." -> up to the first ". "
                    return line.split(":", 1)[1].strip().split(". ")[0].rstrip(".")
    except OSError:
        return None
    return time.strftime("%Y-%m-%d %H:%M", time.localtime(os.path.getmtime(path)))


def clean_old_state():
    cutoff = time.time() - KEEP_DAYS * 86400
    try:
        for name in os.listdir(STATE_DIR):
            p = os.path.join(STATE_DIR, name)
            if os.path.getmtime(p) < cutoff:
                os.remove(p)
    except OSError:
        pass


def main():
    if len(sys.argv) < 2:
        print("nowfile: session_start.py needs the NOW.md path as its argument.")
        return
    now_path = os.path.expanduser(sys.argv[1])
    try:
        data = json.load(sys.stdin)
    except Exception:
        data = {}
    cwd = data.get("cwd") or os.getcwd()
    session_id = data.get("session_id")

    if session_id:
        os.makedirs(STATE_DIR, exist_ok=True)
        state_file = os.path.join(STATE_DIR, f"{session_id}.json")
        if os.path.isfile(state_file):
            os.utime(state_file)  # same session (compact, resume): keep its HEAD
        else:
            with open(state_file, "w") as f:
                json.dump({"started": time.time(), "head": git_head(cwd)}, f)
        clean_old_state()

    if not os.path.isfile(now_path):
        template = os.path.normpath(os.path.join(
            os.path.dirname(os.path.abspath(__file__)),
            "..", "skills", "where-we-left-off", "NOW.template.md"))
        print(
            f"nowfile: NOW.md not found at {now_path}. Run /where-we-left-off to create it "
            f"from the template at {template}."
        )
        return
    if data.get("source") == "compact":
        print(
            f"nowfile: the context was just compacted. This project's state is in "
            f"{now_path} (last updated {last_updated(now_path)}). Read it now, "
            f"without a report or a question, and keep working. Keep it updated "
            f"as the state changes."
        )
        return
    print(
        f"nowfile: current state for this project is in {now_path} "
        f"(last updated {last_updated(now_path)}). Load it only when the user "
        f"runs /where-we-left-off or asks where things stand."
    )


if __name__ == "__main__":
    try:
        main()
    except Exception as e:  # never break a session start
        print(f"nowfile: session_start hook error: {e}")
    sys.exit(0)
