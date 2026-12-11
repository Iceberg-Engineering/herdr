import json
import os
import shutil
import subprocess
import sys
import unittest

from tests.helpers import make_repo

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "plugin", "lib"))

from teams.teamfile import drift  # noqa: E402


class DriftTests(unittest.TestCase):
    def pair(self):
        a, b = make_repo("repo_ok"), make_repo("repo_ok")
        for r in (a, b):
            self.addCleanup(shutil.rmtree, os.path.dirname(r), True)
        return a, b

    def test_identical_is_same(self):
        a, b = self.pair()
        self.assertEqual(drift(a, b), [])

    def test_changed_agent_file(self):
        a, b = self.pair()
        with open(os.path.join(b, ".claude", "agents", "ulla.md"), "a", encoding="utf-8") as f:
            f.write("\nextra\n")
        self.assertEqual(drift(a, b), [".claude/agents/ulla.md"])

    def test_changed_member_file(self):
        a, b = self.pair()
        with open(os.path.join(b, "team", "members", "ulla.md"), "a", encoding="utf-8") as f:
            f.write("\nextra\n")
        self.assertEqual(drift(a, b), ["team/members/ulla.md"])

    def test_github_agent_file(self):
        a, b = self.pair()
        os.makedirs(os.path.join(b, ".github", "agents"))
        with open(os.path.join(b, ".github", "agents", "ulla.agent.md"), "w", encoding="utf-8") as f:
            f.write("x")
        self.assertEqual(drift(a, b), [".github/agents/ulla.agent.md"])

    def test_extra_member_file(self):
        a, b = self.pair()
        with open(os.path.join(b, ".claude", "agents", "kim.md"), "w", encoding="utf-8") as f:
            f.write("x")
        self.assertIn(".claude/agents/kim.md", drift(a, b))

    def test_settings_other_keys_ignored(self):
        a, b = self.pair()
        for r, perms in ((a, ["x"]), (b, ["y"])):
            with open(os.path.join(r, ".claude", "settings.json"), "w", encoding="utf-8") as f:
                json.dump({"agent": "borje", "permissions": perms}, f)
        self.assertEqual(drift(a, b), [])

    def test_settings_agent_differs(self):
        a, b = self.pair()
        with open(os.path.join(b, ".claude", "settings.json"), "w", encoding="utf-8") as f:
            json.dump({"agent": "ulla"}, f)
        self.assertEqual(drift(a, b), [".claude/settings.json#agent"])

    def test_cli(self):
        script = os.path.join(ROOT, "plugin", "bin", "team.py")
        a, b = self.pair()
        r = subprocess.run([sys.executable, "-I", script, "drift", a, b],
                           capture_output=True, text=True, cwd=ROOT)
        self.assertEqual((r.returncode, r.stdout.strip()), (0, "same"))
        with open(os.path.join(b, "team", "team.toml"), "a", encoding="utf-8") as f:
            f.write("\n# x\n")
        r = subprocess.run([sys.executable, "-I", script, "drift", a, b],
                           capture_output=True, text=True, cwd=ROOT)
        self.assertEqual((r.returncode, r.stdout.strip()), (1, "team/team.toml"))


if __name__ == "__main__":
    unittest.main()
