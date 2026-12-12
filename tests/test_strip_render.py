import json
import os
import re
import shutil
import subprocess
import tempfile
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
MOD = os.path.join(ROOT, "strip", "mod")
FIXTURES = os.path.join(ROOT, "strip", "fixtures")
HAVE_HERDR = shutil.which("herdr-app") is not None

WRAPPER = """import Real from "./team.js";
const FIXTURE = %s;
export default class extends Real { init(_p, cx) { super.init(FIXTURE, cx); } }
"""


def spec(fixture=None, props=None):
    """--print-spec of a temp mod whose main.js feeds fixture props to the real view."""
    tmp = tempfile.mkdtemp(prefix="strip-render-")
    try:
        dst = os.path.join(tmp, "team")
        shutil.copytree(MOD, dst)
        if fixture is not None:
            with open(os.path.join(FIXTURES, fixture)) as f:
                status = json.load(f)
            p = {"status": status, "here": ["/home/linus/dev/herdr"],
                 "now": status.get("generated", 1800000000000), "width": 1200, "sel": None}
            p.update(props or {})
            os.rename(os.path.join(dst, "main.js"), os.path.join(dst, "team.js"))
            with open(os.path.join(dst, "main.js"), "w") as f:
                f.write(WRAPPER % json.dumps(p))
        r = subprocess.run(["herdr-app", "check", dst, "--print-spec"],
                           capture_output=True, text=True, timeout=60)
        return r.returncode, r.stdout + r.stderr
    finally:
        shutil.rmtree(tmp, True)


def theme_value(name):
    """Real theme colour, read via a tiny probe mod."""
    tmp = tempfile.mkdtemp(prefix="strip-theme-")
    try:
        dst = os.path.join(tmp, "probe")
        os.makedirs(dst)
        with open(os.path.join(dst, "main.js"), "w") as f:
            f.write('import { View, div } from "gpui-kit";\nimport { theme } from "herdr";\n'
                    'export default class extends View { render() { return div().id("p").child'
                    '("THEME=" + JSON.stringify(theme().%s)); } }\n' % name)
        r = subprocess.run(["herdr-app", "check", dst, "--print-spec"],
                           capture_output=True, text=True, timeout=60)
        m = re.search(r'THEME=\\?"([^"\\]+)\\?"', r.stdout)
        return m.group(1) if m else None
    finally:
        shutil.rmtree(tmp, True)


@unittest.skipUnless(HAVE_HERDR, "herdr-app not installed")
class RenderTests(unittest.TestCase):
    def test_render_feed(self):
        rows = [{"kind": "run", "label": "run", "text": "$ pytest -q", "time": "10:01"},
                {"kind": "say", "label": "say", "text": "All green", "time": "10:02"}]
        code, out = spec("one-team.json", {"sel": "s0", "feed": {"name": "Dana", "path": "/x/t.jsonl", "rows": rows}})
        self.assertEqual(code, 0, out)
        self.assertIn("$ pytest -q", out)
        self.assertIn("All green", out)
        self.assertNotIn("TEAM (ALL MEMBERS)", out)
        code, out = spec("one-team.json", {"sel": "s0", "feed": {"name": "Dana", "path": None, "rows": None}})
        self.assertEqual(code, 0, out)
        self.assertIn("No live feed for this member", out)

    def test_render_detail_output(self):
        code, out = spec("one-team.json", {"sel": "s0"})
        self.assertEqual(code, 0, out)
        self.assertIn("OUTPUT", out)
        self.assertIn("herdr #12", out)
        self.assertIn("Strip mockup", out)
        self.assertIn("1a2b3c4 feat: strip lists output", out)
        self.assertIn("herdr #9", out)  # a recent feature's PR
        for i in ("output-0", "output-1", "recent-0-out-0"):
            line = next(l for l in out.splitlines() if '"%s"' % i in l)
            self.assertIn("on_click", line, i)
        line = next(l for l in out.splitlines() if '"output-2"' in l)
        self.assertNotIn("on_click", line)  # a commit has no link

    def test_render_no_phase_hides_the_bar(self):
        import json as _j
        with open(os.path.join(FIXTURES, "one-team.json")) as f:
            status = _j.load(f)
        for t in status["teams"]:
            t["phase"] = None
            t["feature"] = None
        tmp = os.path.join(FIXTURES, "_nophase.json")
        with open(tmp, "w") as f:
            _j.dump(status, f)
        try:
            code, out = spec("_nophase.json")
            self.assertEqual(code, 0, out)
            self.assertNotIn("phase-seg-", out)
            self.assertIn("no feature in progress", out)
            code, out = spec("_nophase.json", {"sel": "s0"})
            self.assertEqual(code, 0, out)
            self.assertNotIn("detail-phase-", out)
            self.assertIn("no feature in progress", out)
        finally:
            os.remove(tmp)

    def test_render_one_team(self):
        code, out = spec("one-team.json")
        self.assertEqual(code, 0, out)
        self.assertIn("herdr", out)
        self.assertIn("review", out)
        self.assertIn("tests ✓", out)
        self.assertIn("Dana", out)
        self.assertIn("(developer)", out)
        self.assertNotIn("Quinn", out)  # idle members are hidden
        self.assertEqual(len(re.findall(r'phase-seg-\d"', out)), 4, out)
        line = next(l for l in out.splitlines() if '"col-s0"' in l)
        for name in ("ansi3", "ansi1"):
            self.assertNotIn(theme_value(name), line)

    def test_render_needs_you_amber(self):
        amber = theme_value("ansi3")
        self.assertTrue(amber)
        code, out = spec("needs-you.json")
        self.assertEqual(code, 0, out)
        lines = out.splitlines()
        i = next(n for n, l in enumerate(lines) if '"col-s0"' in l)
        self.assertIn(".border_l", lines[i])
        self.assertIn(amber, lines[i])

    def test_render_remote_needs_you_is_a_note(self):
        amber = theme_value("ansi3")
        self.assertTrue(amber)
        with open(os.path.join(FIXTURES, "needs-you.json")) as f:
            status = json.load(f)
        code, out = spec("empty.json", {"remote": [{"login": "kristofer", "status": status}]})
        self.assertEqual(code, 0, out)
        self.assertIn("waiting on kristofer", out)
        line = next(l for l in out.splitlines() if '"col-kristofer:s0"' in l)
        self.assertNotIn(amber, line)

    def test_render_working_row_accent(self):
        accent = theme_value("accent")
        self.assertTrue(accent)
        code, out = spec("one-team.json")
        self.assertEqual(code, 0, out)
        lines = out.splitlines()
        i = next(n for n, l in enumerate(lines) if 'text "Dana' in l)
        self.assertIn(accent, " ".join(lines[max(0, i - 3):i + 1]))

    def test_render_failed_red(self):
        red = theme_value("ansi1")
        code, out = spec("one-team.json", {"status": {"teams": [{
            "session_id": "f1", "project": "p", "phase": "building",
            "checks": {"tests": "failed"}, "members": []}]}})
        self.assertEqual(code, 0, out)
        line = next(l for l in out.splitlines() if '"col-f1"' in l)
        self.assertIn(red, line)
        self.assertIn("tests ✗", out)

    def test_render_remote_owner_narrow(self):
        now = 1800000000000
        code, out = spec("empty.json", {"remote": [{"login": "kim", "status": {
            "generated": now, "teams": [{"session_id": "r1", "project": "far", "phase": "planning",
                                         "members": [{"id": "a", "name": "Ada", "status": "working"}]}]}}]})
        self.assertEqual(code, 0, out)
        self.assertIn("far · kim", out)
        self.assertIn('"col-kim:r1"', out)
        self.assertIn(".w[Number(120.0)]", out)
        self.assertNotIn("Ada", out)  # narrow columns show no member rows

    def test_render_caps_rows(self):
        members = [{"id": "m%d" % i, "name": "Mem%d" % i, "status": "working", "task": "t"}
                   for i in range(6)]
        code, out = spec("one-team.json", {"status": {"teams": [{
            "session_id": "c1", "project": "cap", "repo": "/home/linus/dev/herdr",
            "phase": "building", "members": members}]}})
        self.assertEqual(code, 0, out)
        self.assertEqual(len(re.findall(r'text "Mem\d \(', out)), 0)  # no role -> no parens
        # unknown height: 2 slots -> fitRows shows max(1, 2-1) = 1 row + "+5 more"
        self.assertEqual(len(re.findall(r'text "Mem\d"', out)), 1, out)
        self.assertIn('text "+5 more"', out)

    def test_render_needs_member_listed_last_visible(self):
        members = [{"id": "m%d" % i, "name": "Mem%d" % i, "status": "working"} for i in range(5)]
        members.append({"id": "late", "name": "Late", "status": "waiting"})
        code, out = spec("one-team.json", {"status": {"teams": [{
            "session_id": "n1", "project": "nd", "phase": "building",
            "needs_you": {"member": "late", "question": "ok?"}, "members": members}]}})
        self.assertEqual(code, 0, out)
        self.assertIn('text "Late"', out)  # needs row sorts first, so it is the one shown
        self.assertNotIn('text "Mem0"', out)
        self.assertIn('text "+5 more"', out)

    def test_render_detail_back_button(self):
        code, out = spec("needs-you.json", {"sel": "s0"})
        self.assertEqual(code, 0, out)
        self.assertIn('"back"', out)
        self.assertIn("← all projects", out)
        self.assertIn("Ship with the failing lint?", out)
        self.assertIn("docs/plans/p.md", out)
        self.assertNotIn('"col-s0"', out)  # the detail replaces the strip

    def test_render_detail_remote_no_plan(self):
        now = 1800000000000
        code, out = spec("empty.json", {"sel": "kim:r1", "remote": [{"login": "kim", "status": {
            "generated": now, "teams": [{"session_id": "r1", "project": "far", "phase": "planning",
                                         "plan": "docs/plans/x.md",
                                         "members": [{"id": "a", "name": "Ada", "status": "idle"}]}]}}]})
        self.assertEqual(code, 0, out)
        self.assertIn("← all projects", out)
        self.assertIn("Ada", out)
        self.assertNotIn("docs/plans/x.md", out)
        self.assertNotIn('"plan-link"', out)

    def test_render_stale_sel_shows_strip(self):
        code, out = spec("one-team.json", {"sel": "gone"})
        self.assertEqual(code, 0, out)
        self.assertIn('"col-s0"', out)
        self.assertNotIn("← all projects", out)

    def test_render_detail_plan_escape_no_link(self):
        code, out = spec("one-team.json", {"sel": "s0", "status": {"teams": [{
            "session_id": "s0", "project": "p", "repo": "/home/linus/dev/herdr",
            "plan": "../../etc/passwd", "members": []}]}})
        self.assertEqual(code, 0, out)
        self.assertIn("← all projects", out)
        self.assertNotIn('"plan-link"', out)

    def test_render_sharing_paused(self):
        code, out = spec("one-team.json", {"shareError": "disc: git push: denied"})
        self.assertEqual(code, 0, out)
        self.assertIn("sharing paused", out)
        self.assertIn('"col-s0"', out)
        code, out = spec("empty.json", {"shareError": "offline"})
        self.assertEqual(code, 0, out)
        self.assertIn("sharing paused", out)
        code, out = spec("one-team.json", {"shareError": ""})
        self.assertEqual(code, 0, out)
        self.assertNotIn("sharing paused", out)

    def test_render_empty(self):
        code, out = spec("empty.json")
        self.assertEqual(code, 0, out)
        self.assertIn("No teams running", out)

    def test_render_no_props(self):
        code, out = spec()
        self.assertEqual(code, 0, out)
        self.assertIn("No teams running", out)


if __name__ == "__main__":
    unittest.main()
