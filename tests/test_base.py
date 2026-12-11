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
        text = read("members", "borje.md")
        headings = ["## Who you are", "## Plan together", "## Build in parallel",
                    "## Members on other tools", "## Check", "## Finish",
                    "## Small tasks", "## Doing work yourself",
                    "## When a member needs the user", "## Growing the team",
                    "## Safety", MARKER, "## This project"]
        pos = -1
        for h in headings:
            idx = text.find("\n" + h + "\n")
            self.assertGreater(idx, pos, h)
            pos = idx
        self.assertTrue(text.startswith("# {{name}} \u2014 {{role}}\n"))

    def test_members_neutral_form(self):
        for a in ARCHETYPES | {"borje"}:
            text = read("members", a + ".md")
            self.assertTrue(text.startswith("# {{name}} \u2014 {{role}}\n\n"), a)
            self.assertRegex(text.split("\n")[2], r"^[^.]+\.", a)
            self.assertNotIn("Claude Code", text, a)

    def test_no_tool_front_matter_in_members(self):
        for a in ARCHETYPES | {"borje"}:
            text = read("members", a + ".md")
            self.assertFalse(text.startswith("---"), a)
            for key in ("\nname:", "\nmodel:", "\nisolation:", "\ndescription:"):
                self.assertNotIn(key, text, a)

    def test_every_member_has_marker_once(self):
        for a in ARCHETYPES | {"borje"}:
            lines = read("members", a + ".md").splitlines()
            self.assertEqual(lines.count(MARKER), 1, a)
            after = lines[lines.index(MARKER) + 1:]
            self.assertIn("## This project", after, a)

    def test_team_example_sibling_repos(self):
        text = read("team.example.toml")
        self.assertIn('["../disc_golf", "../disc_golf_sw"]', text)
        self.assertNotIn('[".", "../disc_golf_sw"]', text)
        self.assertIn('base = "', text)

    def test_archetypes_report_back(self):
        for a in ARCHETYPES:
            self.assertIn("Report back to B\u00f6rje; you cannot talk to the user.",
                          read("members", a + ".md"), a)

    def test_member_files_match_archetypes(self):
        self.assertEqual(
            {f[:-3] for f in os.listdir(os.path.join(BASE, "members"))},
            ARCHETYPES | {"borje"})
        self.assertFalse(os.path.exists(os.path.join(BASE, "archetypes")))

    def test_runner_commands_present(self):
        text = read("members", "borje.md")
        for cmd in [
            "codex exec --sandbox read-only -C <dir> -o <report-file> - < <brief-file>",
            "git worktree add <worktree> -b <branch>",
            "codex exec --sandbox workspace-write -C <worktree> -o <report-file> - < <brief-file>",
            'claude -p --agent <id> "<brief>" --permission-mode acceptEdits',
            "--allowedTools Read,Grep,Glob",
            "cd <worktree> &&",
            'copilot --agent=<id> -p "<brief>" -s --no-ask-user',
            "--available-tools=view,glob,grep",
            "-C <worktree> --allow-all-tools",
            "a sub-agent of the tool you run in",
            'cd <worktree> && agy -p "$(cat <brief-file>)" --mode plan > <report-file>',
            'cd <worktree> && agy -p "$(cat <brief-file>)" --mode accept-edits > <report-file>',
            "prior interactive `agy` login",
        ]:
            self.assertIn(cmd, text, cmd)
        self.assertIn("may not be tracked", text)
        self.assertIn("Only `codex` and `antigravity` read a brief file", text)
        self.assertIn("A checker reads a worktree of the change.", text)
        self.assertIn("git worktree add <worktree> <branch>", text)
        self.assertIn('-C <worktree> --available-tools=view,glob,grep', text)

    def test_no_gemini_in_base_texts(self):
        base = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "plugin", "base")
        for root, _, files in os.walk(base):
            for name in files:
                if name == "CHANGELOG.md":
                    continue
                with open(os.path.join(root, name), encoding="utf-8") as f:
                    self.assertNotIn("gemini", f.read().lower(), name)

    def test_changelog_011_states_gemini_migration(self):
        text = read("CHANGELOG.md")
        entry = text[text.index("## 0.1.1"):text.index("## 0.1.0")]
        self.assertIn("gemini", entry)
        self.assertIn("antigravity", entry)

    def test_minor_fixes(self):
        text = read("members", "borje.md")
        self.assertIn("\nneeds_you:\nfinish: merge", text)
        self.assertIn("`needs_you` is `<member-id>: <question>`", text)
        self.assertIn("still need the project's allow rules", text)
        self.assertIn("create one with `git worktree add`", text)
        self.assertIn("phase: planning", text)
        self.assertIn("phase: building", text)
        self.assertIn("For example,", text)
        self.assertNotIn("update team", text.split(MARKER)[0])
        self.assertNotIn("RPG", text)

    def test_only_known_placeholders(self):
        known = {"name", "role", "project", "plans_dir"}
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
        self.assertIn("team/team.toml", text)
        self.assertIn("{{plans_dir}}", text)
        self.assertIn("copilot --agent borje", text)
        self.assertIn(".github/agents/", text)
        self.assertIn(".claude/agents/", text)


if __name__ == "__main__":
    unittest.main()
