import unittest

from teams.steps import describe_step


class StepTests(unittest.TestCase):
    def test_steps(self):
        cases = [
            ("Bash", {"command": "pytest -q\nx"}, "running pytest -q"),
            ("Edit", {"file_path": "/a/b/limit.ts"}, "editing limit.ts"),
            ("Write", {"file_path": "/a/b/x.py"}, "editing x.py"),
            ("Read", {"file_path": "/a/b/limit.ts"}, "reading limit.ts"),
            ("Grep", {"pattern": "foo"}, "searching foo"),
            ("Agent", {"subagent_type": "ulla"}, "starting ulla"),
            ("WebFetch", {"url": "https://example.com/x/y"}, "looking up example.com"),
            ("WebSearch", {"query": "python"}, "looking up python"),
            ("TodoWrite", {}, "TodoWrite"),
        ]
        for name, inp, want in cases:
            self.assertEqual(describe_step(name, inp), want)

    def test_shell_tool_any_case(self):
        for name in ("bash", "Bash", "BASH"):
            self.assertEqual(describe_step(name, {"command": "ls -la"}), "running ls -la")

    def test_truncated(self):
        s = describe_step("Bash", {"command": "x" * 200})
        self.assertEqual(len(s), 60)
        self.assertTrue(s.endswith("…"))

    def test_malformed_inputs_never_raise(self):
        cases = [
            ("Bash", "oops"), ("Bash", ["x"]), ("Edit", {"file_path": None}),
            ("Read", {"file_path": 5}), ("Edit", {"notebook_path": ["a"]}),
            ("Grep", {"pattern": None}), ("Agent", {"subagent_type": None}),
            ("WebFetch", {"url": "http://["}), ("WebFetch", {"url": 7}),
            ("WebSearch", {"query": None}), ("Bash", {"command": None}),
            (None, {}), (None, None), ("Bash", None),
        ]
        for name, inp in cases:
            out = describe_step(name, inp)
            self.assertIsInstance(out, str)
            self.assertLessEqual(len(out), 60)
