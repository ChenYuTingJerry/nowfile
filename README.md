# nowfile

A small method for handing off work state between AI coding sessions.

An AI session loses its working state on `/clear`, after compaction, in a
new session, or on a new computer. Long-term memory doesn't fix that: it
holds facts about you and the project, not "where are we right now".
nowfile keeps that state in one short file per project, `NOW.md`, and adds
two hooks and one skill around it.

This is state handoff, not memory. It's like the note a person leaves for
the next shift.

## What's in it

| path | what it does |
|---|---|
| `skills/orient/NOW.template.md` | the file format: current task, next step, waiting on you, decided, loose ends, where things are |
| `skills/orient/` | `/orient`: find NOW.md, check it against the repo, report in 8 bullets or less, then keep NOW.md updated for the rest of the session |
| `hooks/session_start.py` | SessionStart: prints one line that points at NOW.md (not the whole file) |
| `hooks/stop_check.py` | Stop: if files changed after the last NOW.md update, shows a warning. Never blocks |
| `rules/now-rule.md` | optional: the same update rule for CLAUDE.md / AGENTS.md, for sessions that skip `/orient` |
| `DATA_CONTRACT.md` | what belongs to this repo and what belongs to you |

## How a session uses it

```mermaid
flowchart TD
    A[New session] --> H
    B["Run /clear"] --> H
    C[Auto compact] --> H
    H["SessionStart hook<br/>prints one line"] --> O["You run /orient"]
    O --> F{"NOW.md exists?"}
    F -- yes --> R["Read it and check it<br/>against the repo"]
    R --> P["Report in 8 bullets<br/>or less"]
    F -- no --> T["Offer to create it<br/>from the template"]
    T --> E["Empty NOW.md"]
    E --> Y["You ask the session to check<br/>the project and fill it in"]
    P --> W[You work]
    Y --> W
    W --> S["Stop hook warns if NOW.md<br/>is older than your changes"]
    S --> U[Update NOW.md]
    U -. next session .-> A
```

`/orient` reads, checks and reports, and it doesn't write a first version
on a guess. For a new project, ask the session to check the project and
fill NOW.md in. After you say go ahead, the session keeps NOW.md updated
whenever the state changes.

## Rules of NOW.md

- Pointers, not copies. Link to issues, PRs and files.
- Rewrite, don't append. Git history keeps the old state.
- Under about 100 lines, with a "Last updated" line.
- Update it when the state changes, not only at the end of a session.
- One session owns it at a time. Other sessions send notes instead of editing it.

## Install (Claude Code)

Needs `python3` and `git`.

```bash
git clone https://github.com/ChenYuTingJerry/nowfile ~/Project/nowfile
~/Project/nowfile/install.sh --hooks /path/to/your/NOW.md
```

This links `skills/orient` into `~/.claude/skills/` and prints the hook
config. Paste that into the project's `.claude/settings.local.json`. Then
open a new session and run `/orient`: it offers to create NOW.md from
`skills/orient/NOW.template.md`. You don't need to add anything to CLAUDE.md, because
`/orient` brings the update rule with it. If you often skip `/orient`, add
the rule from `rules/now-rule.md` to the project's CLAUDE.md as well.

Your NOW.md can live anywhere. If the project repo is public, keep it out
of that repo: a private data repo works well (see `DATA_CONTRACT.md`).

## Status

Early. Tested in real sessions on one project, and set up on four more,
all with Claude Code on macOS. Not tested yet: other tools (Codex, Grok
Build and others that read `~/.agents/skills`), Linux, Windows.

## Not included on purpose

- No database, no server, no vector search. Plain Markdown files.
- No automatic summary of the transcript. The session writes NOW.md
  itself, while it still knows what matters.
- No blocking hooks. The Stop hook only warns.
