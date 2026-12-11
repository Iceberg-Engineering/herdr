import json
import os
import re
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
BASE = os.path.join(ROOT, "plugin", "base")
MARKER = "<!-- base above, project below -->"
BUILDERS = {"developer", "hardware", "firmware", "docs"}
ARCHETYPES = BUILDERS | {"reviewer", "tester", "designer", "integration"}


def read(*parts):
    with open(os.path.join(BASE, *parts), encoding="utf-8") as f:
        return f.read()


class BaseTemplateTests(unittest.TestCase):
    def test_borje_sections_in_order(self):
        text = read("borje.md")
        headings = ["## Who you are", "## Plan together", "## Build in parallel",
                    "## Check", "## Finish", "## Small tasks", "## Doing work yourself",
                    "## When a member needs the user", "## Growing the team",
                    "## Safety", MARKER, "## This project"]
        pos = -1
        for h in headings:
            idx = text.find("\n" + h + "\n")
            self.assertGreater(idx, pos, h)
            pos = idx
        self.assertIn("name: borje", text)
        self.assertIn("model: opus", text)

    def test_archetypes_front_matter(self):
        for a in ARCHETYPES:
            text = read("archetypes", a + ".md")
            self.assertIn("\nname: {{name}}\n", text, a)
            self.assertRegex(text, r'\ndescription: "\{\{name\}\} \(\{\{role\}\}\)\.', a)
            self.assertIn("\nmodel: {{model}}\n", text, a)
            self.assertIn("Report back to Börje; you cannot talk to the user.", text, a)

    def test_builders_use_worktree(self):
        found = {a for a in ARCHETYPES
                 if "isolation: worktree" in read("archetypes", a + ".md")}
        self.assertEqual(found, BUILDERS)
        self.assertEqual(
            {f[:-3] for f in os.listdir(os.path.join(BASE, "archetypes"))}, ARCHETYPES)

    def test_only_known_placeholders(self):
        known = {"name", "role", "model", "project"}
        for dirpath, _, files in os.walk(BASE):
            for f in files:
                with open(os.path.join(dirpath, f), encoding="utf-8") as fh:
                    found = set(re.findall(r"{{(\w+)}}", fh.read()))
                self.assertLessEqual(found, known, f)

    def test_changelog_has_current_version(self):
        with open(os.path.join(ROOT, "plugin", ".claude-plugin", "plugin.json")) as f:
            version = json.load(f)["version"]
        self.assertIn("## " + version, read("CHANGELOG.md"))

    def test_agents_md_section(self):
        text = read("agents-md-section.md")
        self.assertIn("## Team", text)
        self.assertIn(".claude/team.toml", text)


if __name__ == "__main__":
    unittest.main()
