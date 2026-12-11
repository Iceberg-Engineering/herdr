import os
import shutil
import tempfile
import unittest

from teams.planstatus import active_plan, parse_plan_status

FULL = """---
feature: daily-limit
phase: building
parts_total: 3
parts_done: 1
checks: review=pending tests=pending
needs_you: frontend: Which copy for the limit banner?
finish: merge
---
# Plan
"""


def plan(phase):
    return "---\nfeature: f\nphase: %s\nparts_total: 1\nparts_done: 0\n---\n" % phase


class ParseTests(unittest.TestCase):
    def test_parse_full(self):
        self.assertEqual(parse_plan_status(FULL), {
            "feature": "daily-limit", "phase": "building",
            "parts_total": 3, "parts_done": 1,
            "checks": {"review": "pending", "tests": "pending"},
            "needs_you": {"member": "frontend", "question": "Which copy for the limit banner?"},
            "finish": "merge", "outcome": None})

    def test_no_front_matter_is_none(self):
        self.assertIsNone(parse_plan_status("# Plan\nphase: building\n"))

    def test_unknown_phase_is_none(self):
        self.assertIsNone(parse_plan_status(plan("dancing")))

    def test_checking_parses(self):
        self.assertEqual(parse_plan_status(plan("checking"))["phase"], "checking")

    def test_reviewing_is_none(self):
        self.assertIsNone(parse_plan_status(plan("reviewing")))

    def test_needs_you_absent_is_none(self):
        self.assertIsNone(parse_plan_status(plan("building"))["needs_you"])


class ActivePlanTests(unittest.TestCase):
    def setUp(self):
        self.repo = tempfile.mkdtemp(prefix="teams-test-")
        self.addCleanup(shutil.rmtree, self.repo, True)
        os.makedirs(os.path.join(self.repo, "plans"))

    def write(self, name, text, mtime):
        p = os.path.join(self.repo, "plans", name)
        with open(p, "w") as f:
            f.write(text)
        os.utime(p, (mtime, mtime))

    def test_active_plan_skips_done(self):
        self.write("old.md", plan("building"), 1000)
        self.write("new.md", plan("done"), 2000)
        path, status = active_plan(self.repo, "plans")
        self.assertEqual(path, os.path.join("plans", "old.md"))
        self.assertEqual(status["phase"], "building")

    def test_active_plan_none(self):
        self.write("a.md", plan("stopped"), 1000)
        self.write("b.md", "no front matter", 2000)
        self.assertIsNone(active_plan(self.repo, "plans"))
        self.assertIsNone(active_plan(self.repo, "missing"))
