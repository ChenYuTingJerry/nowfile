#!/usr/bin/env python3
"""Stop hook: ask Claude to update NOW.md when work happened after it.

Usage (in a hook config):  python3 stop_check.py /path/to/NOW.md

"Work" means a file-changing tool call (Edit, Write, MultiEdit,
NotebookEdit) on a file other than NOW.md, or a new git commit since the
session started (recorded by session_start.py). Edits made by shell
commands (sed -i, heredocs) aren't seen.

When the latest work is newer than NOW.md, the hook returns
{"decision": "block", "reason": ...}. Claude Code then shows the reason to
Claude, which gets one more step to read NOW.md and update it (or leave it, if
nothing in it needs to change) before the turn ends. The text says to read it first,
because Sonnet judged small edits without opening it and missed that they
finished a listed step. It asks only once per new work:
  - not again for the same work (the time is saved in the session state),
  - not while Claude is already in that extra step (stop_hook_active),
  - not when NOW.md doesn't exist yet (/where-we-left-off creates it).
Every error ends in exit 0 with no output: a reminder must never break a
session.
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


def new_commit_time(cwd, start_head):
    """Commit time of HEAD if HEAD moved since the session started."""
    if not start_head:
        return None
    try:
        out = subprocess.run(
            ["git", "-C", cwd, "log", "-1", "--format=%H %ct"],
            capture_output=True, text=True, timeout=5,
        )
        head, ct = out.stdout.split()
        if head != start_head:
            return float(ct)
    except Exception:
        pass
    return None


def state_path(session_id):
    return os.path.join(STATE_DIR, f"{session_id}.json")


def load_state(session_id):
    try:
        with open(state_path(session_id)) as f:
            return json.load(f)
    except Exception:
        return {}


def save_state(session_id, state):
    try:
        os.makedirs(STATE_DIR, exist_ok=True)
        with open(state_path(session_id), "w") as f:
            json.dump(state, f)
    except OSError:
        pass


def main():
    if len(sys.argv) < 2:
        return
    now_path = os.path.realpath(os.path.expanduser(sys.argv[1]))
    try:
        data = json.load(sys.stdin)
    except Exception:
        return
    if data.get("stop_hook_active"):
        return  # Claude is already in the extra step we asked for
    if not os.path.isfile(now_path):
        return  # no NOW.md yet: /where-we-left-off offers to create it
    cwd = data.get("cwd") or os.getcwd()
    session_id = data.get("session_id") or ""
    state = load_state(session_id) if session_id else {}

    times = [t for t in (
        last_edit_time(data.get("transcript_path", ""), now_path),
        new_commit_time(cwd, state.get("head")),
    ) if t]
    if not times:
        return  # no work this session, nothing to say
    work_at = max(times)

    if os.path.getmtime(now_path) >= work_at:
        return  # NOW.md is newer than the work
    if state.get("asked_for", 0) >= work_at:
        return  # already asked about this work
    if session_id:
        state["asked_for"] = work_at
        save_state(session_id, state)
    print(json.dumps({
        "decision": "block",
        "reason": (
            f"nowfile: files changed after the last NOW.md update ({now_path}). "
            "Read NOW.md now, before you decide, and compare it with what you did in "
            "this session. If a line is out of date or the state moved (a decision, a "
            "finished step, a new blocker or next step), update it: keep lines another "
            "session wrote unless you checked they're done, rewrite it under about 100 "
            "lines (if it doesn't fit, ask the user what to close first), give each new "
            "decision a short reason and a link to the details if there are any, and set "
            "\"Last updated\" to the time, the session and what moved in a few words. "
            "If nothing in it needs to change, "
            "leave NOW.md as it is and end your turn without comment."
        ),
    }))


if __name__ == "__main__":
    try:
        main()
    except Exception:
        pass  # a reminder hook must never break a session
    sys.exit(0)
