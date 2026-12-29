# nowfile

Come back to a project, ask "where did we leave off?", and keep working. You
don't have to explain everything to Claude again.

An AI session loses its working state on `/clear`, after compaction, in a
new session, or on a new computer. Long-term memory doesn't fix that: it
holds facts about you and the project, not "where are we right now".

With nowfile, **Claude writes that state down itself**, in one short file per
project, `NOW.md`: what you're doing, the next step, and what waits on you.

- **You decide, Claude tidies.** Claude updates the file while you work, and
  shortens it when it gets long. It asks you only when there's a real choice,
  such as which open item to close.
- **You don't need another notebook.** NOW.md is a bookmark, not the book. It
  links to what you already have: issues, commits, docs or your own notes.
- **It stays out of the way.** A new session gets one line that says where the
  file is. Claude doesn't read the file until you ask or there's work to write
  down, so a quick question costs almost no extra tokens.

This is state handoff, not memory. It's like the note a person leaves for the
next shift. Two hooks and one skill make it work.

> **Supported: Claude Code only, for now.** The hooks use Claude Code's hook
> format, and the install links the skill into `~/.claude/skills/`. NOW.md
> itself is plain Markdown, so you can point any tool at it by hand, but
> other tools (Codex, Grok Build and others) aren't supported or tested yet.

## What's in it

| path | what it does |
|---|---|
| `skills/where-we-left-off/NOW.template.md` | the file format: current task, next step, waiting on you, decided, loose ends, where things are |
| `skills/where-we-left-off/` | `/where-we-left-off`: find NOW.md, check it against the repo, report in 8 bullets or less, then keep NOW.md updated for the rest of the session |
| `hooks/session_start.py` | SessionStart: puts one line into Claude's context that points at NOW.md (not the whole file). After a compact, it asks Claude to read NOW.md quietly and keep working |
| `hooks/stop_check.py` | Stop: if files changed after the last NOW.md update, asks Claude to read NOW.md and update it if needed before the turn ends. Once per new work. If NOW.md is over about 150 lines (9,000 characters), also saves a copy and asks Claude to shorten it, usually once per session |
| `rules/now-rule.md` | optional: the same update rule for CLAUDE.md / AGENTS.md, for sessions that skip `/where-we-left-off` |
| `tools/add_hooks.py` | adds the hooks to a project's `.claude/settings.local.json` (used by `install.sh --hooks`) |
| `tools/release.py`, `.claude/skills/release/` | for this repo only: `/release` checks, drafts and publishes a new version. You don't need it to use nowfile |
| `DATA_CONTRACT.md` | what belongs to this repo and what belongs to you |
| `tests/` | unit tests for the hooks, plus opt-in end-to-end tests with real Claude Code (Python's built-in `unittest`, nothing to install) |

## How a session uses it

```mermaid
flowchart TD
    A[New session] --> H
    B["Run /clear"] --> H
    C[Auto compact] --> H
    H["SessionStart hook<br/>adds one line for Claude"] --> K{"After compact?"}
    K -- yes --> Q["Claude reads NOW.md<br/>quietly, keeps working"]
    Q --> W
    K -- no --> O["You run /where-we-left-off"]
    O --> F{"NOW.md exists?"}
    F -- yes --> R["Read it and check it<br/>against the repo"]
    R --> P["Report in 8 bullets<br/>or less"]
    F -- no --> T["Offer to create it<br/>from the template"]
    T --> E["Empty NOW.md"]
    E --> Y["You ask the session to check<br/>the project and fill it in"]
    P --> W[You work]
    Y --> W
    W --> S["Stop hook: NOW.md older<br/>than the changes, or too long?"]
    S -- "no, or asked before" --> Z["Stays quiet"]
    S -- "yes, once" --> U["Claude updates or<br/>shortens NOW.md"]
    U --> N["NOW.md, where you keep it<br/>repo, private repo<br/>or synced folder"]
    N -. next session .-> A
```

You don't see the SessionStart line: it goes only into Claude's context. After
a new session or `/clear`, Claude waits for you, so quick questions stay
quick. Run `/where-we-left-off` when you want the state loaded. After a
compact, you were mid-task, so Claude reads NOW.md by itself, without a
report.

`/where-we-left-off` reads, checks and reports, and it doesn't write a first
version on a guess. For a new project, ask the session to check the project
and fill NOW.md in. After you say go ahead, the session keeps NOW.md updated
whenever the state changes. If it forgets, the Stop hook asks it once, at the
end of the turn where the work happened.

## Rules of NOW.md

- Pointers, not copies. Link to issues, PRs and files.
- Each decision gets a short reason and a link to the exact file or section
  with the details. NOW.md isn't a memory: the full reasons live in your
  ADRs or design notes.
- Read it right before you write, decide what to change, then rewrite it.
  Don't append: old state goes away; your backup or git history keeps it.
- The "Last updated" line says when, which session, and what moved in a few
  words. Your backup script can use it as the commit message.
- Under about 150 lines, and Claude keeps it there. The hook counts 9,000
  characters, so joining lines doesn't help. Claude removes finished work and
  history, and cuts settled decisions to one line with the reason. It keeps
  every open item. If the file is still too long, it asks you which open item
  to close.
- Before Claude shortens it, the Stop hook saves the full old version in
  `~/.cache/nowfile/backups/`. nowfile never deletes these copies.
- Update it when the state changes, not only at the end of a session.
- Any session may update it. Keep lines another session wrote, unless you
  checked they're done.

## Install (Claude Code)

Needs `python3` and `git`.

```bash
git clone https://github.com/ChenYuTingJerry/nowfile ~/Project/nowfile
~/Project/nowfile/install.sh --hooks /full/path/to/NOW.md /path/to/your/project
```

This links `skills/where-we-left-off` into `~/.claude/skills/` and adds the
two hooks to the project's `.claude/settings.local.json`. It makes a backup
first (in `~/.cache/nowfile/backups/`), keeps your other settings, and running
it again only updates the path. Run the second line once per project. To paste
the config yourself instead, leave out the project folder: then it only prints
it.

Then open a new session and run `/where-we-left-off`: it offers to create
NOW.md from `skills/where-we-left-off/NOW.template.md`. You don't need to add
anything to CLAUDE.md, because `/where-we-left-off` brings the update rule
with it. If you often skip `/where-we-left-off`, add the rule from
`rules/now-rule.md` to the project's CLAUDE.md as well.

## Where to keep NOW.md

nowfile doesn't care where NOW.md lives. The hooks take its path as an
argument, and `/where-we-left-off` looks in this order: a path you give it,
the hook line, a path named in CLAUDE.md or AGENTS.md, then `./NOW.md`. Pick
one place per project:

| where | good for | watch out |
|---|---|---|
| `./NOW.md`, committed | private repos and teams: everyone sees the state | it shows up in diffs and PRs |
| `./NOW.md`, listed in `.git/info/exclude` | public repos, working alone | no backup: it's gone if you delete the clone |
| a private repo, for example `~/notes/<project>/NOW.md` | public repos and many projects: one place, backed up | you commit and push it yourself; nowfile has no sync tool |
| any synced folder, for example `~/Dropbox/nowfile/<project>/NOW.md`, or S3 mounted or synced with rclone | no git: your own tool does the backup | it must be a local file path, so S3 without a mount or sync won't work; two computers editing at once can conflict |

With `./NOW.md`, `/where-we-left-off` finds the file even without the hooks,
but you'd lose the Stop hook and the after-compact reload, so set them up
anyway. Pass the full path to `install.sh --hooks`. More in
`DATA_CONTRACT.md`.

## Status

Early. Claude Code only. Tested in real sessions on two projects, and set
up on three more, all on macOS. Not supported yet: other tools (Codex, Grok
Build and others that read `~/.agents/skills`). On Linux, only the automated
tests run, in GitHub Actions. Not tested yet: Windows.

Both hooks have unit tests. Run them from the repo root:

```bash
python3 -m unittest discover -s tests -v
```

End-to-end tests check that Claude Code itself runs both hooks, that the
SessionStart line reaches Claude, that Claude updates NOW.md only when it
should, that it shortens a long NOW.md without losing open items, and that
`/where-we-left-off` reports NOW.md without changing it.
They're opt-in, because they need the `claude` CLI, your login and a few cents
of tokens per run with Haiku (set `NOWFILE_E2E_MODEL=sonnet` for Sonnet, which
costs more):

```bash
NOWFILE_E2E=1 python3 -m unittest tests.test_e2e -v
```

GitHub Actions runs both on every push to `main` and every pull request
(`.github/workflows/tests.yml`), with Haiku. Every Monday, and on every `v*`
tag, it also runs the end-to-end tests with Sonnet. A release needs that run
too: `tools/release.py` won't publish without it. The end-to-end job needs a
repo secret, `CLAUDE_CODE_OAUTH_TOKEN` (from `claude setup-token`) or
`ANTHROPIC_API_KEY`. Without one, as in pull requests from forks, it's skipped with a warning.

The Stop hook only sees edits made with the Edit, Write,
MultiEdit and NotebookEdit tools, plus new commits. A file changed by a shell
command (for example `sed -i`) doesn't count.

### Version numbers

- **Middle number** (v0.3.0 to v0.4.0): Claude, a hook or the install behaves
  differently. This includes bug fixes, so read the release notes.
- **Last number** (v0.3.0 to v0.3.1): nothing behaves differently, for example
  only the docs changed.

Before v1.0.0, the NOW.md format and the hooks can still change. Older releases
didn't always follow this: v0.2.1 changed what Claude does.

## Not included on purpose

- No database, no server, no vector search. Plain Markdown files.
- No automatic summary of the transcript. The session writes NOW.md
  itself, while it still knows what matters.
- No hook stops your work. The Stop hook asks Claude, not you: once per new
  work to update NOW.md, and at most once more to shorten it if it's too long.
  It asks again to shorten only after the file was short and grew too long
  again. It never asks while NOW.md doesn't exist.
