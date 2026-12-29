---
name: release
description: Release a new version of nowfile. Checks that it's ready, suggests a version, drafts the notes, and publishes only after the user says yes.
argument-hint: "[version, for example v0.4.0]"
disable-model-invocation: true
---

# Release nowfile

`tools/release.py` does the checks and the publish. You do what needs
judgment: is it worth a release, which version, and what the notes say. The
user decides when it goes out.

Never go around the script with your own `git tag` or `gh release`. If a check
fails, fix the cause or report it.

## 1. Look at what changed

- `git status -sb` and `git log --oneline $(git describe --tags --abbrev=0)..HEAD`.
- Uncommitted or unpushed work: stop and show it. Suggest a commit message, but
  commit and push only when the user says so.
- Read the diff since the last tag, not only the commit titles.
- If nothing changed for users (only tests, CI or notes), say so and ask
  whether to release at all.

## 2. Suggest a version

The question is: does Claude, a hook or the install behave differently after
the update? Go by the diff, not by the commit type.

- Yes: the middle number (v0.3.0 to v0.4.0). A bug fix counts too, and so does
  new wording in the skill, a hook message, the template or the rule, if it's
  meant to change what Claude does.
- No: the last number (v0.3.0 to v0.3.1). For example docs, or a typo.
- Not sure: the middle number.
- v1.0.0 is the user's call. Don't suggest it unasked.

If the user gave a version that doesn't fit, say why and ask.

## 3. Run the full tests on GitHub

A normal push only tests with Haiku. A release needs the Sonnet run too.

1. `python3 tools/release.py check <version>`. If only CI fails, go on.
2. `gh workflow run tests.yml --ref main`, then find the run with
   `gh run list --workflow tests.yml --event workflow_dispatch -L 1`.
3. Wait with `gh run watch <id> --exit-status` in the background. Draft the
   notes meanwhile.

If it fails, read the log before anything else:

- GitHub had no machine, or a network error: `gh run rerun <id> --failed`.
- An e2e test failed: models vary, so one rerun is fine. Tell the user. If it
  fails again, treat it as a real bug and stop.

## 4. Draft the notes

Write to `.git/RELEASE_NOTES_<version>.md`, which never gets committed. Read
the last release first and keep its style: `gh release view`.

- First line: the change, in one sentence.
- `## What changed`: what the user notices, then why.
- `## Upgrade`: the exact steps. Check whether an open session needs
  `/where-we-left-off` again, and whether `rules/now-rule.md` changed.
- `## Limits`: what doesn't work or wasn't tested. Don't leave it out.

Only write what you checked. Give the number of runs with any test result. No
private paths, no names of private projects, no em or en dashes.

## 5. Ask

Run the check again. Then show the user the version, the check output and the
full notes, and ask whether to publish. Starting this skill isn't that yes.
Neither is a yes to an earlier version of the notes: if they change, ask again.

## 6. Publish

```bash
python3 tools/release.py publish <version> --title "<what changed>" --notes .git/RELEASE_NOTES_<version>.md
```

If it stops halfway, report what exists (local tag, tag on GitHub, release).
Don't delete or move a tag without asking.

## 7. After

- `gh release view <version>`: check it's published, then give the link.
- The tag starts one more CI run. Say it's running. If it fails, tell the user.
- Update NOW.md: the new version and its commit.
