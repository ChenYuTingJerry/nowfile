#!/usr/bin/env python3
"""Stop hook: warn when work happened but NOW.md wasn't updated after it.

Usage (in a hook config):  python3 stop_check.py /path/to/NOW.md

"Work" means a file-changing tool call (Edit, Write, MultiEdit,
NotebookEdit) on a file other than NOW.md, or a new git commit since the
session started (recorded by session_start.py). If NOW.md was modified
after the last such change, nothing is shown. Pure question-and-answer
turns never warn.

It only warns: it prints {"systemMessage": ...} for the user and exits 0.
It never blocks Claude from stopping.
"""

import json
import os
import subprocess
import sys
from datetime import datetime

STATE_DIR = os.path.expanduser("~/.cache/nowfile/sessions")
EDIT_TOOLS = {"Edit", "Write", "MultiEdit", "NotebookEdit"}


def iso_to_epoch(ts):
    try:
        return datetime.fromisoformat(ts.replace("Z", "+00:00")).timestamp()
    except Exception:
        return None


def last_edit_time(transcript, now_path):
    """Time of the last file-changing tool call that isn't on NOW.md."""
    last = None
    try:
        with open(transcript, encoding="utf-8") as f:
            for line in f:
                if '"tool_use"' not in line:
                    continue
                try:
                    entry = json.loads(line)
                except ValueError:
                    continue
                if entry.get("type") != "assistant" or entry.get("isSidechain"):
                    continue
                content = (entry.get("message") or {}).get("content") or []
                for block in content:
                    if not isinstance(block, dict) or block.get("type") != "tool_use":
                        continue
                    if block.get("name") not in EDIT_TOOLS:
                        continue
                    target = (block.get("input") or {}).get("file_path") or \
                        (block.get("input") or {}).get("notebook_path") or ""
                    if os.path.realpath(os.path.expanduser(target)) == now_path:
                        continue
                    t = iso_to_epoch(entry.get("timestamp", ""))
                    if t and (last is None or t > last):
                        last = t
    except OSError:
        return None
    return last


def new_commit_time(cwd, session_id):
    """Commit time of HEAD if HEAD moved since the session started."""
    try:
        with open(os.path.join(STATE_DIR, f"{session_id}.json")) as f:
            start_head = json.load(f).get("head")
        out = subprocess.run(
            ["git", "-C", cwd, "log", "-1", "--format=%H %ct"],
            capture_output=True, text=True, timeout=5,
        )
        head, ct = out.stdout.split()
        if start_head and head != start_head:
            return float(ct)
    except Exception:
        pass
    return None


def main():
    if len(sys.argv) < 2:
        return
    now_path = os.path.realpath(os.path.expanduser(sys.argv[1]))
    try:
        data = json.load(sys.stdin)
    except Exception:
        return
    cwd = data.get("cwd") or os.getcwd()

    times = [t for t in (
        last_edit_time(data.get("transcript_path", ""), now_path),
        new_commit_time(cwd, data.get("session_id", "")),
    ) if t]
    if not times:
        return  # no work this session, nothing to say
    work_at = max(times)

    now_mtime = os.path.getmtime(now_path) if os.path.isfile(now_path) else 0
    if now_mtime >= work_at:
        return
    print(json.dumps({
        "systemMessage": (
            f"nowfile: files changed after the last NOW.md update. "
            f"If the state moved (decision, finished step, next step), "
            f"update {now_path}."
        )
    }))


if __name__ == "__main__":
    try:
        main()
    except Exception:
        pass  # a warning hook must never break a session
    sys.exit(0)
