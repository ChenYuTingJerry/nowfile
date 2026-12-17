# The NOW.md rule

Paste this into your project's CLAUDE.md or AGENTS.md (or your global one),
and replace the path.

```markdown
## Current state: NOW.md

- The current state of this project is in `<path to NOW.md>`. Read it first
  (or run /orient) before you plan anything.
- Update it as soon as the state changes: a decision, a finished step, a new
  blocker, a new next step. Don't wait for the end of the session.
- Rewrite it, don't append. Keep it under about 100 lines. Use pointers to
  issues, PRs and files, not copies.
- Only write what you checked. Mark guesses as UNVERIFIED.
```
