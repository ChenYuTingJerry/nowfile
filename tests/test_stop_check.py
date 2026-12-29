"""Tests for hooks/stop_check.py (it asks Claude to update NOW.md).

Like test_session_start.py, each test runs the hook as a separate process
with the NOW.md path as its argument and the hook input as JSON on stdin.
HOME is a temp folder, so the session state files are fake ones.

Times: the hook compares NOW.md's file time with the time of the last edit in
the transcript (or of a new commit). The tests set those times on purpose:
T0 is a fixed point, and "before" and "after" are an hour away from it.

Run from the repo root:  python3 -m unittest discover -s tests -v
"""

import json
import os
import subprocess
import sys
import tempfile
import unittest
from datetime import datetime, timezone

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
HOOK = os.path.join(REPO, "hooks", "stop_check.py")

T0 = datetime(2026, 12, 17, 12, 0, tzinfo=timezone.utc).timestamp()
HOUR = 3600


def iso(t):
    return datetime.fromtimestamp(t, timezone.utc).strftime("%Y-%m-%dT%H:%M:%S.000Z")


class StopCheckTest(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.tmp = self._tmp.name
        self.home = os.path.join(self.tmp, "home")
        self.state_dir = os.path.join(self.home, ".cache", "nowfile", "sessions")
        os.makedirs(self.state_dir)
        self.now_path = os.path.join(self.tmp, "NOW.md")
        self.transcript = os.path.join(self.tmp, "transcript.jsonl")
        self.entries = []

    def tearDown(self):
        self._tmp.cleanup()

    # --- helpers -------------------------------------------------------------

    def write_now(self, mtime, size=0, fill="x"):
        """size: total number of characters, filled up with `fill`."""
        text = "Last updated: 2026-12-17 12:00 (test)\n"
        with open(self.now_path, "w", encoding="utf-8") as f:
            f.write(text + fill * (size - len(text)))
        os.utime(self.now_path, (mtime, mtime))

    def tool_use(self, at, name="Edit", path=None, sidechain=False, key="file_path"):
        entry = {
            "type": "assistant",
            "timestamp": iso(at),
            "message": {"content": [{
                "type": "tool_use", "name": name,
                "input": {key: path or os.path.join(self.tmp, "src.py")},
            }]},
        }
        if sidechain:
            entry["isSidechain"] = True
        self.entries.append(entry)

    def run_hook(self, *args, stdin=None, cwd=None, session_id="s1"):
        with open(self.transcript, "w") as f:
            for e in self.entries:
                f.write((e if isinstance(e, str) else json.dumps(e)) + "\n")
        if stdin is None:
            stdin = json.dumps({
                "session_id": session_id,
                "transcript_path": self.transcript,
                "cwd": cwd or self.tmp,
            })
        if not args:
            args = (self.now_path,)
        env = dict(os.environ, HOME=self.home)
        return subprocess.run(
            [sys.executable, HOOK, *args],
            input=stdin, capture_output=True, text=True, env=env, timeout=30,
        )

    def assertAsks(self, out):
        """The hook asks Claude (not the user) to update NOW.md."""
        self.assertEqual(out.returncode, 0)
        answer = json.loads(out.stdout)
        self.assertEqual(answer["decision"], "block")
        self.assertIn("files changed after the last NOW.md update", answer["reason"])
        self.assertIn(os.path.realpath(self.now_path), answer["reason"])
        self.assertIn("the time, the session and what moved", answer["reason"])
        # Without this, Sonnet judged small edits without opening NOW.md.
        self.assertIn("Read NOW.md now, before you decide", answer["reason"])
        self.assertNotIn("systemMessage", answer)

    def assertSilent(self, out):
        self.assertEqual(out.returncode, 0)
        self.assertEqual(out.stdout, "")

    def git(self, repo, *args, date=None):
        env = dict(os.environ, HOME=self.home)
        if date is not None:
            env["GIT_AUTHOR_DATE"] = env["GIT_COMMITTER_DATE"] = f"@{int(date)} +0000"
        return subprocess.run(
            ["git", "-c", "user.name=t", "-c", "user.email=t@example.com", "-C", repo, *args],
            check=True, capture_output=True, text=True, env=env,
        ).stdout.strip()

    def make_repo_with_session_start(self, session_id="s1"):
        """A repo with one commit, recorded as the HEAD at session start."""
        repo = os.path.join(self.tmp, "repo")
        os.makedirs(repo)
        self.git(repo, "init", "-q")
        self.git(repo, "commit", "-q", "--allow-empty", "-m", "first", date=T0 - 2 * HOUR)
        head = self.git(repo, "rev-parse", "HEAD")
        with open(os.path.join(self.state_dir, f"{session_id}.json"), "w") as f:
            json.dump({"started": T0 - 2 * HOUR, "head": head}, f)
        return repo

    # --- file edits ----------------------------------------------------------

    def test_no_work_is_silent(self):
        self.write_now(T0 - HOUR)
        self.assertSilent(self.run_hook())

    def test_edit_after_now_md_warns(self):
        self.write_now(T0 - HOUR)
        self.tool_use(T0)
        self.assertAsks(self.run_hook())

    def test_edit_before_now_md_is_silent(self):
        self.write_now(T0)
        self.tool_use(T0 - HOUR)
        self.assertSilent(self.run_hook())

    def test_only_the_last_edit_counts(self):
        self.write_now(T0)
        self.tool_use(T0 - HOUR)
        self.tool_use(T0 + HOUR)
        self.assertAsks(self.run_hook())

    def test_every_edit_tool_counts(self):
        for name, key in (("Write", "file_path"), ("MultiEdit", "file_path"),
                          ("NotebookEdit", "notebook_path")):
            with self.subTest(tool=name):
                self.entries = []
                self.write_now(T0 - HOUR)
                self.tool_use(T0, name=name, key=key)
                self.assertAsks(self.run_hook(session_id=name))  # own session each

    def test_non_edit_tools_are_ignored(self):
        self.write_now(T0 - HOUR)
        self.tool_use(T0, name="Read")
        self.tool_use(T0, name="Bash")
        self.assertSilent(self.run_hook())

    def test_edits_to_now_md_itself_are_ignored(self):
        self.write_now(T0 - HOUR)
        self.tool_use(T0, path=self.now_path)
        # Same file, other spelling: the hook compares real paths.
        self.tool_use(T0, path=os.path.join(self.tmp, "home", "..", "NOW.md"))
        self.assertSilent(self.run_hook())

    def test_subagent_edits_are_ignored(self):
        self.write_now(T0 - HOUR)
        self.tool_use(T0, sidechain=True)
        self.assertSilent(self.run_hook())

    def test_missing_now_md_is_silent(self):
        # No NOW.md yet: /where-we-left-off creates it, so the hook doesn't nag.
        self.tool_use(T0)
        self.assertSilent(self.run_hook())

    # --- asks once per new work --------------------------------------------

    def test_asks_only_once_for_the_same_work(self):
        self.write_now(T0 - HOUR)
        self.tool_use(T0)
        self.assertAsks(self.run_hook())
        # Claude left NOW.md alone (state didn't move); next turn is pure Q&A.
        self.assertSilent(self.run_hook())

    def test_asks_again_after_new_work(self):
        self.write_now(T0 - HOUR)
        self.tool_use(T0)
        self.assertAsks(self.run_hook())
        self.tool_use(T0 + HOUR)
        self.assertAsks(self.run_hook())

    def test_saves_what_it_asked_about(self):
        self.write_now(T0 - HOUR)
        self.tool_use(T0)
        self.run_hook()
        with open(os.path.join(self.state_dir, "s1.json")) as f:
            self.assertEqual(json.load(f)["asked_for"], T0)

    def test_keeps_the_saved_head_when_saving(self):
        repo = self.make_repo_with_session_start()
        head = self.git(repo, "rev-parse", "HEAD")
        self.write_now(T0 - HOUR)
        self.tool_use(T0)
        self.run_hook(cwd=repo)
        with open(os.path.join(self.state_dir, "s1.json")) as f:
            self.assertEqual(json.load(f)["head"], head)

    def test_silent_during_the_extra_step(self):
        # stop_hook_active: Claude is already continuing because we asked.
        self.write_now(T0 - HOUR)
        self.tool_use(T0)
        stdin = json.dumps({"session_id": "s1", "cwd": self.tmp,
                            "transcript_path": self.transcript, "stop_hook_active": True})
        self.assertSilent(self.run_hook(stdin=stdin))

    # --- too long ------------------------------------------------------------

    def backups(self):
        folder = os.path.join(self.home, ".cache", "nowfile", "backups")
        if not os.path.isdir(folder):
            return []
        return [os.path.join(folder, n) for n in os.listdir(folder)]

    def assertAsksToShorten(self, out, size, behind):
        self.assertEqual(out.returncode, 0)
        answer = json.loads(out.stdout)
        self.assertEqual(answer["decision"], "block")
        self.assertIn(f"NOW.md is too long: {size} characters", answer["reason"])
        # Without the amount, Haiku cut twice as much as it needed to.
        self.assertIn(f"Cut about {size - 8000} characters", answer["reason"])
        self.assertIn("Keep every open item", answer["reason"])
        check = self.assertIn if behind else self.assertNotIn
        check("files changed after the last NOW.md update", answer["reason"])
        # "Leave it as it is" would go against the request to shorten it.
        self.assertNotIn("leave NOW.md as it is", answer["reason"])

    def test_9000_characters_is_fine(self):
        # Three bytes each in UTF-8: the limit counts characters, not bytes.
        self.write_now(T0, size=9000, fill="\u5b57")
        self.tool_use(T0 - HOUR)
        self.assertSilent(self.run_hook())
        self.assertEqual(self.backups(), [])

    def test_too_long_asks_even_when_up_to_date(self):
        # Claude kept NOW.md updated during the work, but only added text.
        self.write_now(T0, size=9001)
        self.tool_use(T0 - HOUR)
        self.assertAsksToShorten(self.run_hook(), 9001, behind=False)

    def test_too_long_and_behind_asks_for_both_at_once(self):
        self.write_now(T0 - HOUR, size=10000)
        self.tool_use(T0)
        self.assertAsksToShorten(self.run_hook(), 10000, behind=True)
        self.assertSilent(self.run_hook())

    def test_saves_a_copy_before_it_asks_to_shorten(self):
        self.write_now(T0, size=10000)
        self.tool_use(T0 - HOUR)
        reason = json.loads(self.run_hook().stdout)["reason"]
        [backup] = self.backups()
        self.assertIn(backup, reason)
        with open(backup) as saved, open(self.now_path) as now:
            self.assertEqual(saved.read(), now.read())

    def test_no_copy_no_request_to_shorten(self):
        with open(os.path.join(self.home, ".cache", "nowfile", "backups"), "w"):
            pass  # a file where the folder should be, so saving a copy fails
        self.write_now(T0 - HOUR, size=10000)
        self.tool_use(T0)
        out = self.run_hook()
        self.assertAsks(out)
        self.assertNotIn("too long", out.stdout)

    def test_too_long_without_work_is_silent(self):
        self.write_now(T0, size=10000)
        self.assertSilent(self.run_hook())

    def test_asks_to_shorten_only_once_while_it_stays_long(self):
        self.write_now(T0, size=10000)
        self.tool_use(T0 - HOUR)
        self.assertAsksToShorten(self.run_hook(), 10000, behind=False)
        # Claude couldn't get it under the limit and asked the user. New work
        # still gets the normal text, without the request to shorten.
        self.tool_use(T0 + HOUR)
        out = self.run_hook()
        self.assertAsks(out)
        self.assertNotIn("too long", out.stdout)

    def test_asks_to_shorten_again_after_it_was_short(self):
        self.write_now(T0, size=10000)
        self.tool_use(T0 - HOUR)
        self.assertAsksToShorten(self.run_hook(), 10000, behind=False)
        self.write_now(T0, size=5000)
        self.assertSilent(self.run_hook())
        self.write_now(T0, size=9500)
        self.assertAsksToShorten(self.run_hook(), 9500, behind=False)

    def test_too_long_without_a_session_id_is_silent(self):
        self.write_now(T0, size=10000)
        self.tool_use(T0 - HOUR)
        self.assertSilent(self.run_hook(session_id=""))

    # --- commits -------------------------------------------------------------

    def test_new_commit_after_now_md_warns(self):
        repo = self.make_repo_with_session_start()
        self.git(repo, "commit", "-q", "--allow-empty", "-m", "second", date=T0)
        self.write_now(T0 - HOUR)
        self.assertAsks(self.run_hook(cwd=repo))

    def test_new_commit_before_now_md_is_silent(self):
        repo = self.make_repo_with_session_start()
        self.git(repo, "commit", "-q", "--allow-empty", "-m", "second", date=T0 - HOUR)
        self.write_now(T0)
        self.assertSilent(self.run_hook(cwd=repo))

    def test_same_head_as_session_start_is_silent(self):
        repo = self.make_repo_with_session_start()
        self.write_now(T0 - 3 * HOUR)  # older than the commit, but it isn't new
        self.assertSilent(self.run_hook(cwd=repo))

    def test_no_session_state_ignores_commits(self):
        repo = self.make_repo_with_session_start(session_id="other")
        self.git(repo, "commit", "-q", "--allow-empty", "-m", "second", date=T0)
        self.write_now(T0 - HOUR)
        self.assertSilent(self.run_hook(cwd=repo, session_id="s1"))

    # --- it never breaks a session -----------------------------------------

    def test_no_argument_is_silent(self):
        out = subprocess.run([sys.executable, HOOK], input="{}", capture_output=True,
                             text=True, env=dict(os.environ, HOME=self.home), timeout=30)
        self.assertSilent(out)

    def test_bad_stdin_is_silent(self):
        self.tool_use(T0)
        self.assertSilent(self.run_hook(stdin="not json"))

    def test_missing_transcript_is_silent(self):
        self.write_now(T0 - HOUR)
        stdin = json.dumps({"session_id": "s1", "cwd": self.tmp,
                            "transcript_path": os.path.join(self.tmp, "nope.jsonl")})
        self.assertSilent(self.run_hook(stdin=stdin))

    def test_broken_transcript_lines_are_skipped(self):
        self.write_now(T0 - HOUR)
        self.entries.append('{"tool_use" broken line')
        self.tool_use(T0)
        self.entries.append('{"type": "tool_use", not json either')
        self.assertAsks(self.run_hook())


if __name__ == "__main__":
    unittest.main()
