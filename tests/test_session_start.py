"""Tests for hooks/session_start.py.

Each test runs the hook the way Claude Code does: as a separate process, with
the NOW.md path as its argument and the hook input as JSON on stdin. HOME is
set to a temp folder, so the state files never touch your real ~/.cache.

Run from the repo root:  python3 -m unittest discover -s tests -v
"""

import json
import os
import subprocess
import sys
import tempfile
import time
import unittest

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
HOOK = os.path.join(REPO, "hooks", "session_start.py")
TEMPLATE = os.path.join(REPO, "skills", "where-we-left-off", "NOW.template.md")


class SessionStartTest(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.tmp = self._tmp.name
        self.home = os.path.join(self.tmp, "home")
        os.makedirs(self.home)
        self.state_dir = os.path.join(self.home, ".cache", "nowfile", "sessions")
        self.now_path = os.path.join(self.tmp, "NOW.md")

    def tearDown(self):
        self._tmp.cleanup()

    def run_hook(self, *args, stdin="{}"):
        env = dict(os.environ, HOME=self.home)
        return subprocess.run(
            [sys.executable, HOOK, *args],
            input=stdin, capture_output=True, text=True, env=env, timeout=30,
        )

    def write_now(self, text):
        with open(self.now_path, "w", encoding="utf-8") as f:
            f.write(text)

    def make_git_repo(self):
        repo = os.path.join(self.tmp, "repo")
        env = dict(os.environ, HOME=self.home)
        git = ["git", "-c", "user.name=t", "-c", "user.email=t@example.com"]
        subprocess.run(git + ["init", "-q", repo], check=True, env=env)
        subprocess.run(git + ["-C", repo, "commit", "-q", "--allow-empty", "-m", "x"],
                       check=True, env=env)
        head = subprocess.run(["git", "-C", repo, "rev-parse", "HEAD"], check=True,
                              capture_output=True, text=True, env=env).stdout.strip()
        return repo, head

    # --- the line it prints -------------------------------------------------

    def test_points_at_existing_now_md_with_last_updated(self):
        self.write_now("# NOW\n\nLast updated: 2026-12-17 13:20 (otel session). Rewrite this file.\n")
        out = self.run_hook(self.now_path)
        self.assertEqual(out.returncode, 0)
        self.assertEqual(
            out.stdout.strip(),
            f"nowfile: current state for this project is in {self.now_path} "
            "(last updated 2026-12-17 13:20 (otel session)). Load it only when the "
            "user runs /where-we-left-off or asks where things stand.",
        )

    def test_last_updated_keeps_what_moved(self):
        self.write_now("Last updated: 2026-12-22 15:10 (ci session), v0.2.1 is out. "
                       "Rewrite this file, never append.\n")
        out = self.run_hook(self.now_path)
        self.assertIn("(last updated 2026-12-22 15:10 (ci session), v0.2.1 is out). Load",
                      out.stdout)

    def test_after_compact_it_asks_to_read_now_md_quietly(self):
        self.write_now("Last updated: 2026-12-17 13:20 (otel session)\n")
        out = self.run_hook(self.now_path, stdin=json.dumps({"source": "compact"}))
        self.assertEqual(out.returncode, 0)
        self.assertEqual(
            out.stdout.strip(),
            f"nowfile: the context was just compacted. This project's state is in "
            f"{self.now_path} (last updated 2026-12-17 13:20 (otel session)). Read it "
            "now, without a report or a question, and keep working. Keep it updated "
            "as the state changes.",
        )

    def test_clear_and_resume_wait_for_the_user(self):
        self.write_now("Last updated: 2026-12-17 13:20 (x)\n")
        for source in ("clear", "resume", "startup"):
            with self.subTest(source=source):
                out = self.run_hook(self.now_path, stdin=json.dumps({"source": source}))
                self.assertIn("Load it only when the user runs /where-we-left-off", out.stdout)

    def test_falls_back_to_file_time_without_last_updated_line(self):
        self.write_now("# NOW\n\nNo date line here.\n")
        mtime = time.mktime((2026, 12, 1, 9, 30, 0, 0, 0, -1))
        os.utime(self.now_path, (mtime, mtime))
        out = self.run_hook(self.now_path)
        self.assertEqual(out.returncode, 0)
        self.assertIn("(last updated 2026-12-01 09:30)", out.stdout)

    def test_missing_now_md_gives_template_path(self):
        out = self.run_hook(self.now_path)
        self.assertEqual(out.returncode, 0)
        self.assertIn(f"NOW.md not found at {self.now_path}", out.stdout)
        self.assertIn("Run /where-we-left-off", out.stdout)
        self.assertIn(f"from the template at {TEMPLATE}.", out.stdout)

    def test_template_path_it_prints_exists(self):
        self.assertTrue(os.path.isfile(TEMPLATE), TEMPLATE)

    def test_expands_tilde_in_path(self):
        now_in_home = os.path.join(self.home, "NOW.md")
        with open(now_in_home, "w") as f:
            f.write("Last updated: 2026-12-17 10:00 (x)\n")
        out = self.run_hook("~/NOW.md")
        self.assertIn(f"is in {now_in_home} ", out.stdout)

    # --- state for the Stop hook -------------------------------------------

    def test_records_git_head_for_the_session(self):
        repo, head = self.make_git_repo()
        self.write_now("Last updated: 2026-12-17 10:00 (x)\n")
        before = time.time()
        self.run_hook(self.now_path, stdin=json.dumps({"session_id": "abc", "cwd": repo}))
        with open(os.path.join(self.state_dir, "abc.json")) as f:
            state = json.load(f)
        self.assertEqual(state["head"], head)
        self.assertGreaterEqual(state["started"], before - 1)

    def test_same_session_keeps_the_head_saved_at_first_start(self):
        # Compact and resume keep the session id. Commits made before the
        # compact must still count as new, so the first HEAD is kept.
        repo, head = self.make_git_repo()
        os.makedirs(self.state_dir)
        with open(os.path.join(self.state_dir, "abc.json"), "w") as f:
            json.dump({"started": 1.0, "head": "first-head", "asked_for": 5.0}, f)
        self.run_hook(self.now_path,
                      stdin=json.dumps({"session_id": "abc", "cwd": repo, "source": "compact"}))
        with open(os.path.join(self.state_dir, "abc.json")) as f:
            self.assertEqual(json.load(f),
                             {"started": 1.0, "head": "first-head", "asked_for": 5.0})

    def test_head_is_null_outside_a_git_repo(self):
        not_repo = os.path.join(self.tmp, "plain")
        os.makedirs(not_repo)
        self.run_hook(self.now_path, stdin=json.dumps({"session_id": "abc", "cwd": not_repo}))
        with open(os.path.join(self.state_dir, "abc.json")) as f:
            self.assertIsNone(json.load(f)["head"])

    def test_no_session_id_writes_no_state(self):
        self.run_hook(self.now_path, stdin="{}")
        self.assertFalse(os.path.exists(self.state_dir))

    def test_removes_state_older_than_seven_days(self):
        os.makedirs(self.state_dir)
        old = os.path.join(self.state_dir, "old.json")
        recent = os.path.join(self.state_dir, "recent.json")
        for p in (old, recent):
            with open(p, "w") as f:
                f.write("{}")
        eight_days_ago = time.time() - 8 * 86400
        os.utime(old, (eight_days_ago, eight_days_ago))
        self.run_hook(self.now_path, stdin=json.dumps({"session_id": "new"}))
        self.assertFalse(os.path.exists(old))
        self.assertTrue(os.path.exists(recent))
        self.assertTrue(os.path.exists(os.path.join(self.state_dir, "new.json")))

    # --- it never breaks a session start -----------------------------------

    def test_no_argument_exits_zero(self):
        out = self.run_hook()
        self.assertEqual(out.returncode, 0)
        self.assertIn("needs the NOW.md path", out.stdout)

    def test_bad_stdin_still_prints_the_line(self):
        out = self.run_hook(self.now_path, stdin="not json")
        self.assertEqual(out.returncode, 0)
        self.assertIn("nowfile: NOW.md not found", out.stdout)

    def test_unwritable_state_dir_exits_zero(self):
        # A file where the .cache folder should be makes os.makedirs fail.
        with open(os.path.join(self.home, ".cache"), "w") as f:
            f.write("")
        out = self.run_hook(self.now_path, stdin=json.dumps({"session_id": "abc"}))
        self.assertEqual(out.returncode, 0)
        self.assertIn("nowfile: session_start hook error:", out.stdout)


if __name__ == "__main__":
    unittest.main()
