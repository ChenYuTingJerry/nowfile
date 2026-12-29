---
name: where-we-left-off
description: Load the project's current state from its NOW.md and report it in a few bullets, checked against the repo. Use when the user runs /where-we-left-off or asks where things stand ("where did we leave off?", "where are we?", "what's next?"). Don't run it on your own at the start of a session or after /clear. After a compaction, read NOW.md quietly instead of running this.
---
# Where we left off: get back on track from NOW.md

NOW.md is a short file that says where the work stands: the current task,
the next step, what waits on the user, and pointers to details. Your job is
to read it, check it against reality, and report. Don't start any work.

## 1. Find NOW.md

Use the first one that exists:

1. A path given as the argument to this skill.
2. The path in the `nowfile:` line that the SessionStart hook printed.
3. A `NOW.md` path named in the project's CLAUDE.md or AGENTS.md.
4. `./NOW.md` in the project root.

If two sources name different paths, use the first one in this list and report the
mismatch. If none exists, say so and offer to create one by copying
`NOW.template.md`, which sits next to this SKILL.md, to the path you found
(for example the path in the hook line). Copy it as it is: don't use another
project's NOW.md as the model, and don't fill it in on a guess.
Don't guess the state from memory or old notes.

## 2. Read it, then check it

Read the whole file. Then check the claims that are cheap to check:

- If it names a branch, commit or PR: `git status -sb`, `git log --oneline -5`.
- If it says a file exists or a step is done, look for it.
- Compare the "Last updated" date with the latest commit and file changes.
  NOW.md newer than the last commit is normal. A commit or a changed file
  newer than NOW.md is a sign that NOW.md may be stale: say so.

NOW.md can be stale. When the repo disagrees with it, the repo wins, and
you report the mismatch. Don't fix NOW.md yet: the user decides.

## 3. Report

In the user's language, at most 8 bullets (the closing question doesn't count):

- Current task (one line)
- Next step (the first concrete action)
- Waiting on the user (decisions only they can make)
- Mismatches found in step 2, if any
- Where the details are (one or two pointers)

Then ask whether to go ahead with the next step. Follow the user's own
pace rules from CLAUDE.md or AGENTS.md (for example, one issue per day).

## 4. For the rest of the session

Once the user says to go ahead, you keep NOW.md up to date for this
session. Other sessions may update it too: there is no owner.

- Update it as soon as the state changes: a decision, a finished step, a new
  blocker, a new next step. Don't wait for the end of the session.
- Read it right before you write, then decide what to change. Keep lines
  another session wrote, unless you checked they're done or the user says
  to drop them. If those lines change what you're doing, tell the user.
- Rewrite it, don't append. Keep it under about 150 lines (9,000
  characters). Use pointers to issues, PRs and files, not copies.
- Tidying NOW.md is your job: the user decides, but never has to clean up. If
  it's too long, remove finished work and history, cut each settled decision to
  one line (what, why in a few words, link), and remove background that a link
  covers or no open item needs. Keep every open item, next step and thing that
  waits on the user, with its dates, names, numbers, links and paths. Say in one
  line what you removed.
- If it still doesn't fit, don't squeeze it in. Ask the user one question:
  which open item to close.
- When you write down a decision, add the reason in a few words and a link
  to the exact file or section with the details, not a whole folder. If the
  details aren't written anywhere, write the reason and skip the link.
- Before you reopen a decision, read what it links to.
- Only write what you checked. Mark guesses as UNVERIFIED.
- Update the "Last updated" line each time: the time, which session, and what
  moved in a few words. It's one line, and it replaces the old text. Example:
  `Last updated: 2026-12-22 15:10 (nowfile session), CI runs the e2e tests.`

The nowfile hooks help with this. After a compact, the SessionStart line asks
you to read NOW.md again without a report: do that, and keep updating it. At
the end of a turn with work in it, the Stop hook may ask you to check
NOW.md: read it first, even after a small edit, then update it if anything in
it needs to change. Otherwise leave the file and stop. It also asks you to
shorten NOW.md when it's over 9,000 characters, and saves a copy first.
