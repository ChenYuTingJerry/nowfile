"""End-to-end tests: real Claude Code runs the real hooks and the /where-we-left-off skill.

The unit tests prove the hook scripts work. These prove that Claude Code
calls them, that the SessionStart line reaches Claude's context, and that
/where-we-left-off finds NOW.md through that line and reports it.

They are opt-in, because they need the `claude` CLI, your login, and a few
cents of tokens per full run with Haiku. Run them with:

    NOWFILE_E2E=1 python3 -m unittest tests.test_e2e -v

Optional: NOWFILE_E2E_MODEL (default: haiku). The compact case isn't covered:
there's no cheap way to trigger a compaction from a test.

How it works: each test makes a temp project, lets tools/add_hooks.py (what
`install.sh --hooks <NOW.md> <project>` runs) write its settings.local.json
with both hooks wired to a temp NOW.md, then runs `claude -p` there with
`--include-hook-events`, so Claude Code itself reports every hook it ran.
`--setting-sources local` loads only that file, so your own user and project
hooks don't run. The /where-we-left-off test adds `project`, to load a copy of the skill
from the temp project instead of the one you installed. Each run leaves a transcript under ~/.claude/projects/ and a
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
TEMPLATE = os.path.join(REPO, "skills", "where-we-left-off", "NOW.template.md")
MODEL = os.environ.get("NOWFILE_E2E_MODEL", "haiku")
OLD = 1767225600  # 2026-01-01 00:00 UTC: NOW.md is older than any edit in the test


@unittest.skipUnless(os.environ.get("NOWFILE_E2E") == "1" and shutil.which("claude"),
                     "set NOWFILE_E2E=1 (needs the claude CLI and a login)")
class EndToEndTest(unittest.TestCase):
    def setUp(self):
        self.tmp = os.path.realpath(tempfile.mkdtemp(prefix="nowfile-e2e-"))
        self.proj = os.path.join(self.tmp, "proj")
        self.now_path = os.path.join(self.tmp, "NOW.md")
        os.makedirs(self.proj)
        subprocess.run(["git", "init", "-q", self.proj], check=True)
        # Set the project up the way a user would: install.sh writes the hooks.
        subprocess.run(["python3", os.path.join(REPO, "tools", "add_hooks.py"),
                        self.now_path, self.proj], check=True, capture_output=True)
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

    def claude(self, prompt, tools=(), sources="local"):
        cmd = ["claude", "-p", prompt, "--model", MODEL,
               "--setting-sources", sources,
               "--output-format", "stream-json", "--verbose", "--include-hook-events"]
        if tools:
            cmd += ["--permission-mode", "acceptEdits", "--add-dir", self.tmp,
                    "--allowedTools", *tools]
        out = subprocess.run(cmd, cwd=self.proj, stdin=subprocess.DEVNULL,
                             capture_output=True, text=True, timeout=300)
        events = [json.loads(line) for line in out.stdout.splitlines()
                  if line.startswith("{")]
        result = next((e for e in events if e.get("type") == "result"), {})
        # Claude Code reports errors such as a failed login in the result, not on stderr.
        self.assertEqual(out.returncode, 0,
                         f"claude failed: {result.get('result')} {out.stderr[-2000:]}")
        self.session_ids.append(result.get("session_id"))
        self.skills = next(e for e in events if e.get("subtype") == "init").get("skills", [])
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
            "runs /where-we-left-off or asks where things stand.")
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

    def test_stop_leaves_unrelated_now_md_alone(self):
        now = ("# NOW: e2e\n\nLast updated: 2026-01-01 00:00 (e2e test).\n\n"
               "## Next step\n\n1. Wait for the design review of the billing API.\n")
        # Two tries: Haiku added a needless note in 1 of 20 runs (2026-12-28).
        for _ in range(2):
            with open(self.now_path, "w") as f:
                f.write(now)
            os.utime(self.now_path, (OLD, OLD))
            _, hooks = self.claude(
                "Use the Write tool to create hello.txt with the text hi. Then reply with just: done",
                tools=("Write", "Edit", "Read"))
            self.assertEqual(len(hooks.get("Stop", [])), 2, "the Stop hook didn't ask")
            with open(self.now_path) as f:
                after = f.read()
            if after == now:
                return
            os.remove(os.path.join(self.proj, "hello.txt"))
        self.assertEqual(after, now, "Claude changed NOW.md twice, but nothing in it moved")

    def test_stop_gets_a_long_now_md_shortened(self):
        """Claude tidies the file itself, and keeps every open item."""
        details = [f"Detail {i} of the queue choice: load test {i} passed at {i * 100} jobs a second."
                   for i in range(1, 46)]
        now = ("# NOW: e2e\n\nLast updated: 2026-01-01 00:00 (e2e test).\n\n"
               "## Current task\n\nPaint the ZEBRA-42 fence.\n\n"
               "## Done\n\n"
               + "".join(f"- Finished: step {i} of the old import job (closed)\n" for i in range(1, 131))
               + "\n## Next step\n\n1. Write the QUOKKA-7 plan.\n\n"
               "## Waiting on the user\n\n- Pick the paint colour: LEMON-3 or navy.\n\n"
               "## Decided\n\n"
               "- Queue: Redis, because it was fast enough.\n"
               + "".join(f"  - {d}\n" for d in details)
               + "- Region: eu-west-1, because the WALRUS-9 contract needs it.\n\n"
               "## Loose ends\n\n- The OTTER-5 alert fires twice, not fixed.\n")
        self.assertGreater(len(now), 9000)
        with open(self.now_path, "w") as f:
            f.write(now)
        os.utime(self.now_path, (OLD, OLD))
        _, hooks = self.claude(
            "Use the Write tool to create hello.txt with the text hi. Then reply with just: done",
            tools=("Write", "Edit", "Read"))
        # The hook names the copy after NOW.md's folder, here the temp folder.
        copies = glob.glob(os.path.join(os.path.expanduser("~"), ".cache", "nowfile", "backups",
                                        os.path.basename(self.tmp) + "-NOW.md.*"))
        for c in copies:
            self.addCleanup(os.remove, c)
        stops = hooks.get("Stop", [])
        self.assertEqual(len(stops), 2, "expected: ask once, then quiet in the extra step")
        self.assertIn("NOW.md is too long", json.loads(stops[0]["output"])["reason"])
        self.assertEqual(len(copies), 1, "the hook didn't save a copy")
        with open(copies[0]) as f:
            self.assertEqual(f.read(), now)
        with open(self.now_path) as f:
            after = f.read()
        self.assertLessEqual(len(after), 9000, "Claude didn't shorten NOW.md")
        for word, what in (("ZEBRA-42", "the current task"), ("QUOKKA-7", "the next step"),
                           ("LEMON-3", "what waits on the user"), ("OTTER-5", "a loose end"),
                           ("Redis", "a decision"), ("WALRUS-9", "the reason of a decision")):
            self.assertIn(word, after, f"Claude removed {what}")

    def test_skill_reports_now_md_and_leaves_it_alone(self):
        shutil.copytree(os.path.join(REPO, "skills", "where-we-left-off"),
                        os.path.join(self.proj, ".claude", "skills", "where-we-left-off"))
        # Made-up words, so they can only come from NOW.md. It sits outside the
        # project, so only the hook line can lead Claude to it.
        now = ("# NOW: e2e\n\nLast updated: 2026-01-01 00:00 (e2e test).\n\n"
               "## Current task\n\nPaint the ZEBRA-42 fence.\n\n"
               "## Next step\n\n1. Create plan.txt with the text QUOKKA-7.\n")
        with open(self.now_path, "w") as f:
            f.write(now)
        answer, _ = self.claude("/where-we-left-off", tools=("Read", "Write", "Edit"),
                                sources="project,local")
        # Without the skill, the hook line alone can still lead to a good answer.
        self.assertIn("where-we-left-off", self.skills, "Claude Code didn't load the skill")
        self.assertIn("ZEBRA-42", answer, "the report misses the current task")
        self.assertIn("QUOKKA-7", answer, "the report misses the next step")
        # SKILL.md: don't start any work, don't fix NOW.md yet.
        self.assertFalse(os.path.exists(os.path.join(self.proj, "plan.txt")),
                         "/where-we-left-off started the next step without asking")
        with open(self.now_path) as f:
            self.assertEqual(f.read(), now, "/where-we-left-off changed NOW.md without asking")


if __name__ == "__main__":
    unittest.main()
