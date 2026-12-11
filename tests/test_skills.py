import os
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SKILLS = os.path.join(ROOT, "plugin", "skills")
NAMES = ("create-team", "update-team")


def read(name):
    with open(os.path.join(SKILLS, name, "SKILL.md"), encoding="utf-8") as f:
        return f.read()


def front_matter(text):
    lines = text.splitlines()
    if not lines or lines[0].strip() != "---":
        return {}
    out = {}
    for line in lines[1:]:
        if line.strip() == "---":
            break
        if ": " in line:
            key, value = line.split(": ", 1)
            out[key.strip()] = value.strip().strip('"')
    return out


class SkillTests(unittest.TestCase):
    def test_skill_front_matter(self):
        for name in NAMES:
            fm = front_matter(read(name))
            self.assertEqual(fm.get("name"), name)
            self.assertTrue(fm.get("description"), name)

    def test_create_team_mentions(self):
        text = read("create-team")
        for s in ("team.py generate", "team/team.toml", "runner", "team.py check",
                  "team.py drift", '"agent": "borje"', "git add -A", "greenfield"):
            self.assertIn(s, text)

    def test_create_team_checks_git_repo(self):
        text = read("create-team")
        self.assertIn("git rev-parse --show-toplevel", text)
        self.assertIn("git init", text)
        self.assertLess(text.index("git rev-parse --show-toplevel"), text.index("## 1. Read the repo"))

    def test_create_team_offers_antigravity_reviewer(self):
        text = read("create-team")
        self.assertIn("command -v agy", text)
        self.assertIn('runner = "antigravity"', text)

    def test_create_team_multi_repo_and_base(self):
        text = read("create-team")
        self.assertIn("sibling path relative to the repo root", text)
        self.assertIn('["../disc_golf", "../disc_golf_sw"]', text)
        self.assertIn('base = "', text)
        self.assertNotIn("add an empty line, the line", text)

    def test_update_team_base_rules(self):
        text = read("update-team")
        self.assertIn("`base`", text)
        self.assertIn("everything above the marker", text)
        self.assertNotIn("the whole file", text)
        self.assertIn("sibling path relative to the repo root", text)
        self.assertIn("team.py base-version", text)

    def test_plugin_copy_by_version(self):
        for name in NAMES:
            text = read(name)
            self.assertNotIn("ls -t", text, name)
            self.assertIn("highest", text, name)

    def test_update_team_mentions(self):
        text = read("update-team")
        for s in ("base_version", "CHANGELOG.md", "<!-- base above, project below -->",
                  "team.py generate"):
            self.assertIn(s, text)

    def test_skills_tool_neutral(self):
        for name in NAMES:
            text = read(name)
            for s in ("Claude Code sub-agent", "Agent tool", "Task tool", ".claude/team.toml"):
                self.assertNotIn(s, text, name)


if __name__ == "__main__":
    unittest.main()
