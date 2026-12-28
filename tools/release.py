#!/usr/bin/env python3
"""Release nowfile: the checks that must pass, then the publish itself.

    python3 tools/release.py check v0.4.0
    python3 tools/release.py publish v0.4.0 --title "what changed" --notes FILE

"check" changes nothing on GitHub (it only runs `git fetch`). "publish" runs
the same checks first and stops if one fails, so a release can't skip them.
Then it tags HEAD, pushes the tag and creates the GitHub release.

The /release skill (.claude/skills/release) covers the parts that need
judgment: the version, the notes, and Jerry's yes before "publish".
"""

import argparse
import json
import re
import subprocess
import sys

WORKFLOW = "tests.yml"
E2E_STEP = "Run the e2e tests"  # skipped, not failed, when the login is missing
JOBS = ("unit (ubuntu-latest)", "unit (macos-latest)", "e2e (haiku)", "e2e (sonnet)")
SECTIONS = ("## What changed", "## Upgrade", "## Limits")


def run(*cmd):
    return subprocess.run(cmd, capture_output=True, text=True, timeout=120)


def out(*cmd):
    r = run(*cmd)
    if r.returncode != 0:
        raise RuntimeError(f"{' '.join(cmd[:3])} failed: {r.stderr.strip()[-300:]}")
    return r.stdout.strip()


def parse(version):
    m = re.fullmatch(r"v(\d+)\.(\d+)\.(\d+)", version)
    return tuple(map(int, m.groups())) if m else None


def check_version(version):
    new = parse(version)
    if not new:
        return f"{version} doesn't look like v1.2.3"
    # Ask GitHub too: a tag can exist there and not here.
    remote = re.findall(r"refs/tags/(v[\d.]+)$", out("git", "ls-remote", "--tags", "origin"), re.M)
    tags = set(out("git", "tag").split()) | set(remote)
    if version in tags:
        return f"the tag {version} already exists"
    old = max(filter(None, map(parse, tags)), default=None)
    if old:
        a, b, c = old
        allowed = [(a, b, c + 1), (a, b + 1, 0), (a + 1, 0, 0)]
        if new not in allowed:
            names = ", ".join("v%d.%d.%d" % t for t in allowed)
            return f"the next version after v{a}.{b}.{c} is one of {names}"
    return None


def check_git():
    if out("git", "branch", "--show-current") != "main":
        return "not on main"
    if out("git", "status", "--porcelain"):
        return "there are uncommitted changes"
    if out("git", "rev-parse", "HEAD") != out("git", "rev-parse", "origin/main"):
        return "HEAD isn't the same commit as origin/main (push or pull first)"
    return None


def check_ci():
    """One run on this exact commit where every job passed, Sonnet included."""
    sha = out("git", "rev-parse", "HEAD")
    runs = json.loads(out("gh", "run", "list", "--workflow", WORKFLOW, "--commit", sha,
                          "--json", "databaseId,status,conclusion"))
    why = f"no {WORKFLOW} run on {sha[:7]}"
    for r in runs:
        if r["status"] != "completed" or r["conclusion"] != "success":
            why = f"run {r['databaseId']} is {r['conclusion'] or r['status']}"
            continue
        jobs = {j["name"]: j for j in json.loads(
            out("gh", "run", "view", str(r["databaseId"]), "--json", "jobs"))["jobs"]}
        missing = [n for n in JOBS if jobs.get(n, {}).get("conclusion") != "success"]
        skipped = [n for n in JOBS if n.startswith("e2e") and n not in missing and not any(
            s["name"] == E2E_STEP and s["conclusion"] == "success" for s in jobs[n]["steps"])]
        if not missing and not skipped:
            return None
        why = f"run {r['databaseId']} didn't test: {', '.join(missing + skipped)}"
    return f"{why}. Start a full run: gh workflow run {WORKFLOW} --ref main"


def check_notes(path):
    try:
        with open(path, encoding="utf-8") as f:
            text = f.read()
    except OSError as e:
        return str(e)
    lines = text.splitlines()
    missing = [s for s in SECTIONS if s not in lines]
    if missing:
        return f"missing in the notes: {', '.join(missing)}"
    if re.search("[\u2013\u2014]", text):
        return "the notes have an em or en dash"
    return None


def checks(version, notes=None):
    todo = [("version", lambda: check_version(version)), ("git", check_git), ("CI", check_ci)]
    if notes:
        todo.append(("notes", lambda: check_notes(notes)))
    ok = True
    try:
        out("git", "fetch", "-q", "origin")
    except Exception as e:
        print(f"FAIL  fetch: {e}")
        return False
    for name, fn in todo:
        try:
            problem = fn()
        except Exception as e:  # a check that can't run counts as failed
            problem = str(e)
        print(f"FAIL  {name}: {problem}" if problem else f"ok    {name}")
        ok = ok and not problem
    return ok


def main():
    p = argparse.ArgumentParser(description="Check or publish a nowfile release.")
    p.add_argument("action", choices=["check", "publish"])
    p.add_argument("version", help="for example v0.4.0")
    p.add_argument("--title", help="what changed, a few words (for the tag)")
    p.add_argument("--notes", help="file with the release notes")
    a = p.parse_args()
    if a.action == "publish" and not (a.title and a.notes):
        p.error("publish needs --title and --notes")
    if not checks(a.version, a.notes):
        print("Not ready." if a.action == "check" else "Not published.")
        return 1
    if a.action == "check":
        print(f"Ready to publish {a.version}.")
        return 0
    create = ["gh", "release", "create", a.version, "--verify-tag",
              "--title", a.version, "--notes-file", a.notes]
    try:
        out("git", "tag", "-a", a.version, "-m", f"{a.version}: {a.title}")
        out("git", "push", "origin", f"refs/tags/{a.version}")
        print(out(*create))
    except RuntimeError as e:
        print(f"Stopped halfway: {e}\nLook at `git tag`, the tags on GitHub and "
              "`gh release list` before you try again.")
        return 1
    print(f"Published {a.version}.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
