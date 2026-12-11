import os
import subprocess
import sys
import tempfile
import unittest

from tests.helpers import make_repo

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "plugin", "lib"))

from teams.teamfile import ID_RE, check_team, find_repo_root, load_team  # noqa: E402


class TeamFileTests(unittest.TestCase):
    def repo(self, name):
        repo = make_repo(name)
        self.addCleanup(__import__("shutil").rmtree, os.path.dirname(repo), True)
        return repo

    def test_ok_repo_has_no_problems(self):
        self.assertEqual(check_team(self.repo("repo_ok")), [])

    def test_check_reports_all(self):
        problems = check_team(self.repo("repo_broken"))
        for needle in ("finish", "leader", "ulla.md", '"agent"'):
            self.assertEqual(
                len([p for p in problems if needle in p]) >= 1, True, (needle, problems)
            )
        lines = [next(p for p in problems if n in p) for n in ("finish", "leader", "ulla.md", '"agent"')]
        self.assertEqual(len(set(lines)), 4)
        self.assertTrue(any("runner" in p for p in problems), problems)

    def test_old_location_reported(self):
        repo = self.repo("repo_ok")
        with open(os.path.join(repo, ".claude", "team.toml"), "w") as f:
            f.write("x = 1\n")
        self.assertIn(".claude/team.toml: team definition moved to team/team.toml", check_team(repo))

    def test_id_re_rejects_trailing_newline(self):
        self.assertIsNone(ID_RE.match("x\n"))
        self.assertIsNotNone(ID_RE.match("x-1"))

    def test_bad_runner_reported(self):
        repo = self.repo("repo_ok")
        path = os.path.join(repo, "team", "team.toml")
        with open(path, encoding="utf-8") as f:
            text = f.read()
        with open(path, "w", encoding="utf-8") as f:
            f.write(text.replace('runner = "codex"', 'runner = "gpt"'))
        self.assertTrue(any("runner" in p and "gpt" in p for p in check_team(repo)))

    def test_antigravity_runner_accepted_gemini_gpt_rejected(self):
        repo = self.repo("repo_ok")
        path = os.path.join(repo, "team", "team.toml")
        with open(path, encoding="utf-8") as f:
            text = f.read()
        for runner, ok in (("antigravity", True), ("gemini", False), ("gpt", False)):
            with open(path, "w", encoding="utf-8") as f:
                f.write(text.replace('runner = "codex"', f'runner = "{runner}"'))
            bad = [p for p in check_team(repo) if "runner" in p]
            self.assertEqual(bad == [], ok, bad)

    def _set_base(self, repo, value):
        path = os.path.join(repo, "team", "team.toml")
        with open(path, encoding="utf-8") as f:
            text = f.read()
        with open(path, "w", encoding="utf-8") as f:
            f.write(text.replace('runner = "codex"', f'runner = "codex"\nbase = "{value}"', 1))

    def test_member_base_loaded_and_accepted(self):
        repo = self.repo("repo_ok")
        self._set_base(repo, "reviewer")
        self.assertIn("reviewer", [m.base for m in load_team(repo).members])
        base = os.path.join(ROOT, "plugin", "base", "members")
        self.assertEqual(check_team(repo, base), [])

    def test_member_base_must_exist(self):
        repo = self.repo("repo_ok")
        self._set_base(repo, "juggler")
        base = os.path.join(ROOT, "plugin", "base", "members")
        self.assertTrue(any("juggler" in p and "base" in p for p in check_team(repo, base)))
        self.assertEqual(check_team(repo), [])

    def test_member_base_no_path(self):
        repo = self.repo("repo_ok")
        self._set_base(repo, "../x")
        self.assertTrue(any("base" in p for p in check_team(repo)))

    def test_member_file_marker_required(self):
        repo = self.repo("repo_ok")
        with open(os.path.join(repo, "team", "members", "ulla.md"), "w") as f:
            f.write("Hardware.\n")
        problems = check_team(repo)
        self.assertTrue(any("team/members/ulla.md" in p and "base above" in p for p in problems), problems)

    def test_missing_agent_file_reported_stale(self):
        repo = self.repo("repo_ok")
        os.remove(os.path.join(repo, ".claude", "agents", "ulla.md"))
        self.assertIn(".claude/agents/ulla.md: out of date, run team.py generate", check_team(repo))

    def test_path_traversal_member_id_not_opened(self):
        repo = self.repo("repo_ok")
        p = os.path.join(repo, "team", "team.toml")
        with open(p, encoding="utf-8") as f:
            text = f.read()
        with open(p, "w", encoding="utf-8") as f:
            f.write(text.replace('id = "kim"', 'id = "../x"'))
        with open(os.path.join(repo, "team", "x.md"), "w") as f:
            f.write("no marker\n")
        problems = check_team(repo)
        self.assertTrue(any("'../x'" in p and "must match" in p for p in problems), problems)
        self.assertFalse(any("x.md" in p for p in problems), problems)

    def test_no_team_returns_none(self):
        with tempfile.TemporaryDirectory() as d:
            self.assertIsNone(load_team(d))

    def test_broken_toml_does_not_raise(self):
        with tempfile.TemporaryDirectory() as d:
            os.makedirs(os.path.join(d, "team"))
            with open(os.path.join(d, "team", "team.toml"), "w") as f:
                f.write("= =")
            team = load_team(d)
            self.assertIsNotNone(team)
            self.assertTrue(team.errors)

    def test_find_repo_root(self):
        repo = self.repo("repo_ok")
        sub = os.path.join(repo, "team", "members")
        self.assertEqual(find_repo_root(sub), repo)
        with tempfile.TemporaryDirectory() as d:
            self.assertIsNone(find_repo_root(d))

    def test_unreadable_member_file_reported(self):
        repo = self.repo("repo_ok")
        with open(os.path.join(repo, "team", "members", "ulla.md"), "wb") as f:
            f.write(b"\xff\xfe\x80bad")
        problems = check_team(repo)
        self.assertTrue(any("cannot read" in p for p in problems), problems)

    def test_cli_exit_codes(self):
        script = os.path.join(ROOT, "plugin", "bin", "team.py")
        ok = subprocess.run([sys.executable, "-I", script, "check", self.repo("repo_ok")],
                            capture_output=True, text=True, cwd=ROOT)
        self.assertEqual(ok.returncode, 0, ok.stderr)
        self.assertEqual(ok.stdout.strip(), "ok")
        bad = subprocess.run([sys.executable, "-I", script, "check", self.repo("repo_broken")],
                             capture_output=True, text=True, cwd=ROOT)
        self.assertEqual(bad.returncode, 1)
        self.assertTrue(bad.stdout.strip())


if __name__ == "__main__":
    unittest.main()
