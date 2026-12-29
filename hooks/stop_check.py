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
finished a listed step.

It also asks Claude to shorten a NOW.md that is over SIZE_LIMIT characters, in
a session with work in it, even when NOW.md is newer than the work. Claude adds
text but rarely removes it, and the user shouldn't have to tidy the file. The
limit counts characters, not lines, because Haiku got under a line limit by
joining lines. The hook saves a copy in BACKUP_DIR first, and doesn't ask if it
can't. It asks this once per session, and again only if the file got under the
limit and grew past it again.

It asks only once per new work:
  - not again for the same work (the time is saved in the session state),
  - not while Claude is already in that extra step (stop_hook_active),
  - not when NOW.md doesn't exist yet (/where-we-left-off creates it).
Every error ends in exit 0 with no output: a reminder must never break a
session.
"""

import json
import os
import shutil
import subprocess
import sys
import time
from datetime import datetime

STATE_DIR = os.path.expanduser("~/.cache/nowfile/sessions")
EDIT_TOOLS = {"Edit", "Write", "MultiEdit", "NotebookEdit"}
BACKUP_DIR = os.path.expanduser("~/.cache/nowfile/backups")
SIZE_LIMIT = 9000  # characters, about 150 lines of 60
ROOM = 1000  # cut this much below the limit, so the next few lines still fit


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


def count_chars(path):
    try:
        with open(path, encoding="utf-8", errors="replace") as f:
            return len(f.read())
    except OSError:
        return 0


def save_backup(now_path):
    """Copy NOW.md to BACKUP_DIR, so a wrong cut can be undone."""
    project = os.path.basename(os.path.dirname(now_path)) or "project"
    backup = os.path.join(
        BACKUP_DIR, f"{project}-NOW.md.{time.strftime('%Y%m%d-%H%M%S')}")
    try:
        os.makedirs(BACKUP_DIR, exist_ok=True)
        shutil.copy2(now_path, backup)
        return backup
    except OSError:
        return None


def update_text(now_path):
    return (
        f"nowfile: files changed after the last NOW.md update ({now_path}). "
        "Read NOW.md now, before you decide, and compare it with what you did in "
        "this session. If a line is out of date or the state moved (a decision, a "
        "finished step, a new blocker or next step), update it: keep lines another "
        "session wrote unless you checked they're done, rewrite it under about "
        f"{SIZE_LIMIT} characters, give each new "
        "decision a short reason and a link to the details if there are any, and set "
        "\"Last updated\" to the time, the session and what moved in a few words. "
    )


def shorten_text(now_path, size, backup):
    return (
        f"nowfile: NOW.md is too long: {size} characters, and the limit is about "
        f"{SIZE_LIMIT} ({now_path}). Tidying it is your job, not the user's, so "
        f"read it and shorten it now. Cut about {size - SIZE_LIMIT + ROOM} characters, "
        "and not much more than that. The full old version is saved in "
        f"{backup}, so you can cut without fear of losing something. "
        "Remove finished work and the history of how things got here. Cut each settled "
        "decision to one line: what was decided, why in a few words, and its link. "
        "Remove background that a link already covers or that no open item needs. "
        "Keep every open item, next step and thing that waits on the user, each with "
        "its dates, names, numbers, links and file paths; cut only the story around "
        "them. Keep the list of where things are too. Joining lines doesn't help, "
        "because the limit counts characters. Don't move text to another file. "
        "If it's still too long after that, ask the user "
        "one question: which open item to close. Tell the user in one line what you "
        "removed and where the old version is, without a new size, because you can't "
        "count it exactly. "
    )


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

    # Behind: work is newer than NOW.md, and we haven't asked about it yet.
    behind = os.path.getmtime(now_path) < work_at and state.get("asked_for", 0) < work_at
    size = count_chars(now_path)
    too_long = size > SIZE_LIMIT
    # Without a session id we can't remember that we asked, so don't start.
    shorten = too_long and session_id and not state.get("asked_to_shorten")
    backup = save_backup(now_path) if shorten else None

    before = dict(state)
    if behind:
        state["asked_for"] = work_at
    state["asked_to_shorten"] = too_long
    if session_id and state != before:
        save_state(session_id, state)

    if backup:
        # Shortening rewrites the file anyway, so one text covers both.
        reason = (update_text(now_path) if behind else "") + shorten_text(now_path, size, backup)
    elif behind:
        reason = update_text(now_path) + (
            "If nothing in it needs to change, "
            "leave NOW.md as it is and end your turn without comment.")
    else:
        return
    print(json.dumps({
        "decision": "block",
        "reason": reason.strip(),
    }))


if __name__ == "__main__":
    try:
        main()
    except Exception:
        pass  # a reminder hook must never break a session
    sys.exit(0)
