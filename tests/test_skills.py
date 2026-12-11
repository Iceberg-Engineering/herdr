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
