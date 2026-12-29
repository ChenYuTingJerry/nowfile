# Data contract

nowfile has two layers. Keeping them apart means you can update nowfile
without losing your own files, and you can share nowfile without sharing
your data.

## System layer (this repo, safe to update)

Everything in this repo: `skills/`, `hooks/`, `tools/`, `rules/`,
`install.sh` and the docs. An update may replace any of these. Don't keep
your own changes here; if you need a change, copy the file into your user
layer or send a pull request.

## User layer (yours, never touched by an update)

- Your `NOW.md` files, wherever you keep them.
- The hook config in your projects (`.claude/settings.local.json`) and the
  rule you pasted into your CLAUDE.md / AGENTS.md.
- Anything else you write: notes, inboxes, a private data repo.

An update of nowfile never touches the user layer. nowfile writes to it
only when you run a command that asks for it:

- `install.sh` creates symlinks in `~/.claude/skills/`.
- `install.sh --hooks <NOW.md> <project>` adds the two hooks to that
  project's `.claude/settings.local.json`. It makes a backup first (in `~/.cache/nowfile/backups/`), keeps
  every other setting, and changes nothing if the file isn't valid JSON.
  Without `<project>`, it only prints the config for you to paste.

The hooks never write NOW.md themselves. Claude writes it, in your session,
when `/where-we-left-off` or the Stop hook asks it to. Before the Stop hook asks
Claude to shorten a long NOW.md, it saves a copy in `~/.cache/nowfile/backups/`.

## Where to keep the user layer

- Private project: `NOW.md` in the project root is fine.
- Public project: keep NOW.md out of the repo. Either list it in
  `.git/info/exclude`, or keep it in a private data repo and point to it
  with an absolute path.
- A private data repo can also back up other local-only files (memory,
  local settings). Keep it private: git history keeps any secret you commit,
  even after you delete it. A secret scanner in a pre-commit hook (for
  example gitleaks) helps.
