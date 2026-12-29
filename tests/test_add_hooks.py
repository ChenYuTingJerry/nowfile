"""Tests for tools/add_hooks.py and `install.sh --hooks <NOW.md> <project>`.

Every test works in a temp folder with HOME pointing there too, so nothing
touches your real projects or ~/.claude.

Run from the repo root:  python3 -m unittest discover -s tests -v
"""

import glob
import json
import os
import subprocess
import sys
import tempfile
import unittest

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
TOOL = os.path.join(REPO, "tools", "add_hooks.py")
INSTALL = os.path.join(REPO, "install.sh")
START = os.path.join(REPO, "hooks", "session_start.py")
STOP = os.path.join(REPO, "hooks", "stop_check.py")


class AddHooksTest(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.tmp = os.path.realpath(self._tmp.name)
        self.home = os.path.join(self.tmp, "home")
        self.proj = os.path.join(self.tmp, "proj")
        os.makedirs(self.home)
        os.makedirs(self.proj)
        self.settings = os.path.join(self.proj, ".claude", "settings.local.json")
        self.now_path = os.path.join(self.tmp, "data", "NOW.md")
        self.env = dict(os.environ, HOME=self.home)

    def tearDown(self):
        self._tmp.cleanup()

    def run_tool(self, *args, cwd=None):
        return subprocess.run([sys.executable, TOOL, *args], capture_output=True,
                              text=True, env=self.env, cwd=cwd, timeout=30)

    def add(self):
        return self.run_tool(self.now_path, self.proj)

    def write_settings(self, data):
        os.makedirs(os.path.dirname(self.settings), exist_ok=True)
        with open(self.settings, "w") as f:
            f.write(data if isinstance(data, str) else json.dumps(data))

    def read_settings(self):
        with open(self.settings) as f:
            return json.load(f)

    def commands(self, event):
        return [h["command"] for g in self.read_settings()["hooks"].get(event, [])
                for h in g["hooks"]]

    def backups(self):
        return glob.glob(os.path.join(self.home, ".cache", "nowfile", "backups", "*"))

    # --- a new project -------------------------------------------------------

    def test_creates_the_file_with_both_hooks(self):
        out = self.add()
        self.assertEqual(out.returncode, 0, out.stderr)
        self.assertEqual(self.commands("SessionStart"),
                         [f'python3 "{START}" "{self.now_path}"'])
        self.assertEqual(self.commands("Stop"), [f'python3 "{STOP}" "{self.now_path}"'])
        start_group = self.read_settings()["hooks"]["SessionStart"][0]
        self.assertEqual(start_group["matcher"], "startup|resume|clear|compact")
        self.assertEqual(start_group["hooks"][0]["timeout"], 10)
        self.assertEqual(self.backups(), [])  # nothing to back up

    def test_the_written_hook_actually_runs(self):
        self.add()
        cmd = self.commands("SessionStart")[0]
        out = subprocess.run(cmd, shell=True, input="{}", capture_output=True,
                             text=True, env=self.env, timeout=30)
        self.assertIn(f"NOW.md not found at {self.now_path}", out.stdout)

    def test_relative_and_tilde_paths_become_absolute(self):
        out = self.run_tool("data/NOW.md", "proj", cwd=self.tmp)
        self.assertEqual(out.returncode, 0, out.stderr)
        self.assertIn(f'"{self.now_path}"', self.commands("Stop")[0])
        out = self.run_tool("~/NOW.md", self.proj)
        self.assertIn(f'"{os.path.join(self.home, "NOW.md")}"', self.commands("Stop")[0])

    # --- an existing file ----------------------------------------------------

    def test_keeps_other_settings_and_other_hooks(self):
        other = {"type": "command", "command": "echo other-start"}
        self.write_settings({
            "permissions": {"allow": ["Bash(ls:*)"]},
            "model": "sonnet",
            "hooks": {
                "SessionStart": [{"matcher": "startup", "hooks": [other]}],
                "PreToolUse": [{"matcher": "Bash", "hooks": [
                    {"type": "command", "command": "echo pre"}]}],
            },
        })
        self.add()
        data = self.read_settings()
        self.assertEqual(data["permissions"], {"allow": ["Bash(ls:*)"]})
        self.assertEqual(data["model"], "sonnet")
        self.assertEqual(data["hooks"]["PreToolUse"][0]["hooks"][0]["command"], "echo pre")
        self.assertEqual(self.commands("SessionStart"),
                         ["echo other-start", f'python3 "{START}" "{self.now_path}"'])

    def test_backs_up_before_changing(self):
        self.write_settings({"model": "sonnet"})
        self.add()
        backups = self.backups()
        self.assertEqual(len(backups), 1)
        with open(backups[0]) as f:
            self.assertEqual(json.load(f), {"model": "sonnet"})
        self.assertTrue(os.path.basename(backups[0]).startswith("proj-settings.local.json."))
        # Nothing new next to the settings file, so no backup can be committed.
        self.assertEqual(os.listdir(os.path.dirname(self.settings)), ["settings.local.json"])

    def test_second_run_changes_nothing(self):
        self.add()
        with open(self.settings) as f:
            first = f.read()
        out = self.add()
        self.assertEqual(out.returncode, 0)
        self.assertIn("already set up", out.stdout)
        with open(self.settings) as f:
            self.assertEqual(f.read(), first)
        self.assertEqual(self.backups(), [])

    def test_a_new_path_replaces_the_old_nowfile_hooks(self):
        self.write_settings({"hooks": {
            "SessionStart": [{"matcher": "startup", "hooks": [
                {"type": "command", "command": 'python3 "/old/nowfile/hooks/session_start.py" "/old/NOW.md"'},
                {"type": "command", "command": "echo keep-me"}]}],
            "Stop": [{"hooks": [
                {"type": "command", "command": 'python3 "/old/nowfile/hooks/stop_check.py" "/old/NOW.md"'}]}],
        }})
        self.add()
        self.assertEqual(self.commands("SessionStart"),
                         ["echo keep-me", f'python3 "{START}" "{self.now_path}"'])
        self.assertEqual(self.commands("Stop"), [f'python3 "{STOP}" "{self.now_path}"'])

    # --- errors: change nothing --------------------------------------------

    def test_invalid_json_is_left_alone(self):
        self.write_settings('{"model": "sonnet",')
        out = self.add()
        self.assertEqual(out.returncode, 1)
        self.assertIn("isn't valid JSON", out.stderr)
        with open(self.settings) as f:
            self.assertEqual(f.read(), '{"model": "sonnet",')
        self.assertEqual(self.backups(), [])

    def test_non_object_json_is_left_alone(self):
        self.write_settings("[1, 2]")
        out = self.add()
        self.assertEqual(out.returncode, 1)
        with open(self.settings) as f:
            self.assertEqual(f.read(), "[1, 2]")

    def test_missing_project_folder_is_an_error(self):
        out = self.run_tool(self.now_path, os.path.join(self.tmp, "nope"))
        self.assertEqual(out.returncode, 1)
        self.assertIn("project folder not found", out.stderr)
        self.assertFalse(os.path.exists(os.path.join(self.tmp, "nope")))

    # --- git-ignore warning ------------------------------------------------

    def git(self, *args):
        subprocess.run(["git", "-C", self.proj, *args], check=True,
                       capture_output=True, env=self.env)

    def test_warns_when_not_git_ignored(self):
        self.git("init", "-q")
        out = self.add()
        self.assertIn("isn't git-ignored", out.stdout)

    def test_quiet_when_git_ignored(self):
        self.git("init", "-q")
        with open(os.path.join(self.proj, ".git", "info", "exclude"), "a") as f:
            f.write(".claude/settings.local.json\n")
        out = self.add()
        self.assertNotIn("isn't git-ignored", out.stdout)

    # --- through install.sh ------------------------------------------------

    def run_install(self, *args):
        return subprocess.run(["bash", INSTALL, *args], capture_output=True,
                              text=True, env=self.env, timeout=30)

    def test_install_with_project_writes_the_file(self):
        out = self.run_install("--hooks", self.now_path, self.proj)
        self.assertEqual(out.returncode, 0, out.stderr)
        self.assertTrue(os.path.islink(os.path.join(self.home, ".claude", "skills", "where-we-left-off")))
        self.assertEqual(self.commands("Stop"), [f'python3 "{STOP}" "{self.now_path}"'])

    def old_link(self, target):
        """Make ~/.claude/skills/orient, the skill's name before v0.4.0."""
        link = os.path.join(self.home, ".claude", "skills", "orient")
        os.makedirs(os.path.dirname(link), exist_ok=True)
        os.symlink(target, link)
        return link

    def test_install_removes_our_old_skill_link(self):
        link = self.old_link(os.path.join(os.path.dirname(INSTALL), "skills", "orient"))
        self.assertEqual(self.run_install().returncode, 0)
        self.assertFalse(os.path.lexists(link))

    def test_install_keeps_someone_elses_orient(self):
        link = self.old_link(os.path.join(self.home, "my-orient"))
        self.assertEqual(self.run_install().returncode, 0)
        self.assertTrue(os.path.lexists(link))

    def test_install_without_project_only_prints(self):
        out = self.run_install("--hooks", self.now_path)
        self.assertEqual(out.returncode, 0, out.stderr)
        self.assertIn('"SessionStart"', out.stdout)
        self.assertIn("Or let install.sh add it for you", out.stdout)
        self.assertFalse(os.path.exists(self.settings))

    def test_install_passes_on_errors(self):
        self.write_settings("not json")
        out = self.run_install("--hooks", self.now_path, self.proj)
        self.assertNotEqual(out.returncode, 0)


if __name__ == "__main__":
    unittest.main()
