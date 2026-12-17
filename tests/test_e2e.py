"""End-to-end tests: real Claude Code runs the real hooks.

The unit tests prove the hook scripts work. These prove that Claude Code
calls them, and that the SessionStart line reaches Claude's context.

They are opt-in, because they need the `claude` CLI, your login, and a few
cents of tokens (about $0.01 per full run with Haiku). Run them with:

    NOWFILE_E2E=1 python3 -m unittest tests.test_e2e -v

Optional: NOWFILE_E2E_MODEL (default: haiku). The compact case isn't covered:
there's no cheap way to trigger a compaction from a test.

How it works: each test makes a temp project with a .claude/settings.local.json
that wires both hooks to a temp NOW.md, then runs `claude -p` there with
`--include-hook-events`, so Claude Code itself reports every hook it ran.
`--setting-sources local` loads only that file, so your own user and project
hooks don't run. Each run leaves a transcript under ~/.claude/projects/ and a
state file under ~/.cache/nowfile/sessions/; the test deletes both.
"""

import glob
import json
import os
import shutil
import subprocess
import tempfile
import unittest

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
TEMPLATE = os.path.join(REPO, "skills", "orient", "NOW.template.md")
MODEL = os.environ.get("NOWFILE_E2E_MODEL", "haiku")
OLD = 1767225600  # 2026-01-01 00:00 UTC: NOW.md is older than any edit in the test


@unittest.skipUnless(os.environ.get("NOWFILE_E2E") == "1" and shutil.which("claude"),
                     "set NOWFILE_E2E=1 (needs the claude CLI and a login)")
class EndToEndTest(unittest.TestCase):
    def setUp(self):
        self.tmp = os.path.realpath(tempfile.mkdtemp(prefix="nowfile-e2e-"))
        self.proj = os.path.join(self.tmp, "proj")
        self.now_path = os.path.join(self.tmp, "NOW.md")
        os.makedirs(os.path.join(self.proj, ".claude"))
        subprocess.run(["git", "init", "-q", self.proj], check=True)
        hook = lambda name: (f'python3 "{os.path.join(REPO, "hooks", name)}" '
                             f'"{self.now_path}"')
        settings = {"hooks": {
            "SessionStart": [{"matcher": "startup|resume|clear|compact", "hooks": [
                {"type": "command", "command": hook("session_start.py"), "timeout": 10}]}],
            "Stop": [{"hooks": [
                {"type": "command", "command": hook("stop_check.py"), "timeout": 10}]}],
        }}
        with open(os.path.join(self.proj, ".claude", "settings.local.json"), "w") as f:
            json.dump(settings, f)
        self.session_ids = []

    def tearDown(self):
        home = os.path.expanduser("~")
        for sid in self.session_ids:
            state = os.path.join(home, ".cache", "nowfile", "sessions", f"{sid}.json")
            if os.path.exists(state):
                os.remove(state)
            # The transcript folder is named after the project path; only
            # remove it if it's this test's temp project.
            for t in glob.glob(os.path.join(home, ".claude", "projects", "*", f"{sid}.jsonl")):
                folder = os.path.dirname(t)
                if "nowfile-e2e-" in os.path.basename(folder):
                    shutil.rmtree(folder, ignore_errors=True)
        shutil.rmtree(self.tmp, ignore_errors=True)

    def write_now(self):
        with open(self.now_path, "w") as f:
            f.write("# NOW: e2e\n\nLast updated: 2026-01-01 00:00 (e2e test). Rewrite this file.\n")
        os.utime(self.now_path, (OLD, OLD))

    def claude(self, prompt, tools=()):
        cmd = ["claude", "-p", prompt, "--model", MODEL,
               "--setting-sources", "local",
               "--output-format", "stream-json", "--verbose", "--include-hook-events"]
        if tools:
            cmd += ["--permission-mode", "acceptEdits", "--add-dir", self.tmp,
                    "--allowedTools", *tools]
        out = subprocess.run(cmd, cwd=self.proj, stdin=subprocess.DEVNULL,
                             capture_output=True, text=True, timeout=300)
        self.assertEqual(out.returncode, 0, out.stderr[-2000:])
        events = [json.loads(line) for line in out.stdout.splitlines() if line.strip()]
        result = next(e for e in events if e.get("type") == "result")
        self.session_ids.append(result.get("session_id"))
        hooks = {}
        for e in events:
            if e.get("subtype") == "hook_response":
                hooks.setdefault(e["hook_event"], []).append(e)
        return result.get("result") or "", hooks

    def only(self, hooks, event):
        self.assertIn(event, hooks, f"Claude Code didn't run the {event} hook")
        self.assertEqual(len(hooks[event]), 1)
        response = hooks[event][0]
        self.assertEqual(response.get("exit_code"), 0)
        return response.get("output") or ""

    def test_session_start_line_reaches_claude(self):
        self.write_now()
        answer, hooks = self.claude(
            # Claude sees it as "SessionStart:startup hook success: nowfile: ...".
            "Look at the system reminders and hook output in your context. Quote, "
            "word for word, any text that mentions NOW.md. If there is none, reply NONE.")
        line = self.only(hooks, "SessionStart")
        self.assertEqual(
            line.strip(),
            f"nowfile: current state for this project is in {self.now_path} "
            "(last updated 2026-01-01 00:00 (e2e test)). Load it only when the user "
            "runs /orient or asks where things stand.")
        self.assertIn(f"nowfile: current state for this project is in {self.now_path}", answer)
        # Pure Q&A: the Stop hook runs but has nothing to say.
        self.assertEqual(self.only(hooks, "Stop"), "")

    def test_missing_now_md_points_at_template(self):
        _, hooks = self.claude("Reply with just: ok")
        line = self.only(hooks, "SessionStart")
        self.assertIn(f"NOW.md not found at {self.now_path}", line)
        self.assertIn(f"from the template at {TEMPLATE}.", line)

    def test_stop_asks_claude_to_update_now_md_once(self):
        with open(self.now_path, "w") as f:
            f.write("# NOW: e2e\n\nLast updated: 2026-01-01 00:00 (e2e test).\n\n"
                    "## Next step\n\n1. Create hello.txt with the text hi.\n")
        os.utime(self.now_path, (OLD, OLD))
        _, hooks = self.claude(
            "Use the Write tool to create hello.txt with the text hi. Then reply with just: done",
            tools=("Write", "Edit", "Read"))
        self.assertTrue(os.path.isfile(os.path.join(self.proj, "hello.txt")),
                        "Claude didn't write the file, so the test proves nothing")
        stops = hooks.get("Stop", [])
        self.assertEqual(len(stops), 2, "expected: ask once, then quiet in the extra step")
        self.assertTrue(all(e.get("exit_code") == 0 for e in stops))
        first = json.loads(stops[0]["output"])
        self.assertEqual(first["decision"], "block")
        self.assertIn(self.now_path, first["reason"])
        self.assertEqual(stops[1].get("output") or "", "")
        # The finished step was the NOW.md next step, so Claude should update it.
        self.assertGreater(os.path.getmtime(self.now_path), OLD,
                           "Claude got the request but didn't update NOW.md")


if __name__ == "__main__":
    unittest.main()
