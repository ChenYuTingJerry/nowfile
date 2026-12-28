"""Tests for tools/release.py, with a local remote and a fake `gh`.

Nothing here reaches GitHub.
"""

import json
import os
import subprocess
import sys
import tempfile
import unittest

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SCRIPT = os.path.join(REPO, "tools", "release.py")
FAKE_GH = """#!{python}
import json, os, sys
d = json.load(open(os.environ["FAKE_GH"]))
a = sys.argv[1:]
if a[:2] == ["run", "list"]:
    print(json.dumps(d["runs"] if a[a.index("--commit") + 1] == d["sha"] else []))
elif a[:2] == ["run", "view"]:
    print(json.dumps({{"jobs": d["jobs"]}}))
elif a[:2] == ["release", "create"]:
    open(os.environ["FAKE_GH"] + ".created", "w").write(" ".join(a))
    print("https://example.test/release")
else:
    sys.exit("unexpected: " + " ".join(a))
"""


def job(name, step="success"):
    return {"name": name, "conclusion": "success",
            "steps": [{"name": "Run the e2e tests", "conclusion": step}]}


class ReleaseTest(unittest.TestCase):
    def setUp(self):
        t = tempfile.TemporaryDirectory()
        self.addCleanup(t.cleanup)
        self.tmp = os.path.realpath(t.name)
        self.repo = os.path.join(self.tmp, "repo")
        self.remote = os.path.join(self.tmp, "remote.git")
        self.env = dict(os.environ, HOME=self.tmp, GIT_CONFIG_NOSYSTEM="1",
                        PATH=self.tmp + os.pathsep + os.environ["PATH"],
                        FAKE_GH=os.path.join(self.tmp, "gh.json"))
        for k in ("AUTHOR", "COMMITTER"):
            self.env[f"GIT_{k}_NAME"] = "t"
            self.env[f"GIT_{k}_EMAIL"] = "t@example.test"
        gh = os.path.join(self.tmp, "gh")
        with open(gh, "w") as f:
            f.write(FAKE_GH.format(python=sys.executable))
        os.chmod(gh, 0o755)
        self.git("init", "-q", "--bare", self.remote, cwd=self.tmp)
        self.git("init", "-q", "-b", "main", self.repo, cwd=self.tmp)
        self.git("remote", "add", "origin", self.remote)
        self.git("commit", "-q", "--allow-empty", "-m", "first")
        self.git("tag", "-a", "v0.3.0", "-m", "v0.3.0")
        self.git("push", "-q", "origin", "main", "v0.3.0")
        self.notes = os.path.join(self.tmp, "notes.md")
        self.write_notes("Intro.\n\n## What changed\n\n- a\n\n## Upgrade\n\n- b\n\n## Limits\n\n- c\n")
        self.gh()

    def git(self, *args, cwd=None):
        return subprocess.run(["git", *args], cwd=cwd or self.repo, env=self.env,
                              check=True, capture_output=True, text=True).stdout.strip()

    def write_notes(self, text):
        with open(self.notes, "w") as f:
            f.write(text)

    def gh(self, conclusion="success", jobs=None):
        if jobs is None:
            jobs = [job(n) for n in ("unit (ubuntu-latest)", "unit (macos-latest)",
                                     "e2e (haiku)", "e2e (sonnet)")]
        with open(self.env["FAKE_GH"], "w") as f:
            json.dump({"sha": self.git("rev-parse", "HEAD"), "jobs": jobs, "runs": [
                {"databaseId": 1, "status": "completed", "conclusion": conclusion}]}, f)

    def release(self, action="check", version="v0.4.0", *extra):
        if action == "publish":
            extra = ("--title", "new thing", "--notes", self.notes)
        r = subprocess.run([sys.executable, SCRIPT, action, version, *extra],
                           cwd=self.repo, env=self.env, capture_output=True, text=True)
        return r.returncode, r.stdout + r.stderr

    def assertBlocked(self, text, version="v0.4.0"):
        """Both actions stop with this reason, and nothing gets published."""
        for action in ("check", "publish"):
            code, output = self.release(action, version)
            self.assertEqual(code, 1, output)
            self.assertIn(text, output)
        self.assertNotIn("v0.4.0", self.git("ls-remote", "--tags", "origin"))
        self.assertFalse(os.path.exists(self.env["FAKE_GH"] + ".created"))

    def test_check_passes_and_changes_nothing(self):
        code, output = self.release()
        self.assertEqual(code, 0, output)
        self.assertEqual(self.git("tag"), "v0.3.0")

    def test_publish_tags_pushes_and_creates(self):
        code, output = self.release("publish")
        self.assertEqual(code, 0, output)
        self.assertEqual(self.git("rev-parse", "v0.4.0^{commit}"), self.git("rev-parse", "HEAD"))
        self.assertEqual(self.git("tag", "-l", "--format=%(contents:subject)", "v0.4.0"),
                         "v0.4.0: new thing")
        self.assertIn("refs/tags/v0.4.0", self.git("ls-remote", "--tags", "origin"))
        with open(self.env["FAKE_GH"] + ".created") as f:
            self.assertIn("release create v0.4.0 --verify-tag", f.read())

    def test_versions(self):
        for v in ("v0.3.1", "v0.4.0", "v1.0.0"):
            self.assertEqual(self.release(version=v)[0], 0, v)
        self.assertBlocked("already exists", "v0.3.0")
        self.assertBlocked("is one of v0.3.1, v0.4.0, v1.0.0", "v0.5.0")
        self.assertBlocked("doesn't look like", "0.4.0")

    def test_tag_only_on_the_remote(self):
        self.git("tag", "v0.3.1")
        self.git("push", "-q", "origin", "v0.3.1")
        self.git("tag", "-d", "v0.3.1")
        self.assertBlocked("already exists", "v0.3.1")

    def test_uncommitted_changes(self):
        open(os.path.join(self.repo, "x"), "w").close()
        self.assertBlocked("uncommitted changes")

    def test_not_pushed(self):
        self.git("commit", "-q", "--allow-empty", "-m", "second")
        self.gh()
        self.assertBlocked("isn't the same commit as origin/main")

    def test_other_branch(self):
        self.git("checkout", "-q", "-b", "side")
        self.assertBlocked("not on main")

    def test_ci_failed(self):
        self.gh(conclusion="failure")
        self.assertBlocked("run 1 is failure")

    def test_ci_ran_on_another_commit(self):
        self.git("commit", "-q", "--allow-empty", "-m", "second")
        self.git("push", "-q", "origin", "main")
        self.assertBlocked("no tests.yml run on")

    def test_push_run_without_sonnet_is_not_enough(self):
        self.gh(jobs=[job("unit (ubuntu-latest)"), job("unit (macos-latest)"), job("e2e (haiku)")])
        self.assertBlocked("didn't test: e2e (sonnet)")

    def test_green_e2e_job_that_skipped_its_tests(self):
        # Without a login secret the job passes, but runs no test.
        self.gh(jobs=[job("unit (ubuntu-latest)"), job("unit (macos-latest)"),
                      job("e2e (haiku)"), job("e2e (sonnet)", step="skipped")])
        self.assertBlocked("didn't test: e2e (sonnet)")

    def test_bad_notes(self):
        for text, why in (("## What changed\n", "missing in the notes: ## Upgrade, ## Limits"),
                          ("## What changed\n## Upgrade\n## Limits\na \u2014 b\n", "dash")):
            self.write_notes(text)
            code, output = self.release("publish")
            self.assertEqual(code, 1)
            self.assertIn(why, output)
        self.assertEqual(self.git("tag"), "v0.3.0")


if __name__ == "__main__":
    unittest.main()
