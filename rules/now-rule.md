# The NOW.md rule

Paste this into your project's CLAUDE.md or AGENTS.md (or your global one),
and replace the path.

```markdown
## Current state: NOW.md

- The current state of this project is in `<path to NOW.md>`. Read it first
  (or run /where-we-left-off) before you plan anything.
- Update it as soon as the state changes: a decision, a finished step, a new
  blocker, a new next step. Don't wait for the end of the session.
- Read it right before you write: other sessions may have changed it. Keep
  their lines unless you checked they're done.
- Rewrite it, don't append. Keep it under about 100 lines. If the new state
  doesn't fit, ask the user what to finish or close first. Use pointers to
  issues, PRs and files, not copies.
- Give each decision a short reason and a link to the exact file or section
  with the details (no link if there isn't one). Before you reopen a
  decision, read what it links to.
- Set the "Last updated" line each time: the time, which session, and what
  moved in a few words.
- Only write what you checked. Mark guesses as UNVERIFIED.
```
