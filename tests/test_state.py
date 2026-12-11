import json
import os
import shutil
import tempfile
import unittest

from teams.state import record, state_dir
from tests.helpers import FULL_RUN, make_repo, payload

NOW = 1_800_000_000_000

DONE_PLAN = """---
feature: daily-limit
phase: done
parts_total: 3
parts_done: 3
outcome: merged
---
# Plan: daily limit
"""


class StateBase(unittest.TestCase):
    def setUp(self):
        self.sdir = tempfile.mkdtemp(prefix="teams-state-")
        self.addCleanup(shutil.rmtree, self.sdir, True)

    def repo(self, fixture="repo_ok"):
        repo = make_repo(fixture)
        self.addCleanup(shutil.rmtree, os.path.dirname(repo), True)
        return repo

    def replay(self, repo, names=FULL_RUN, start=NOW):
        for i, name in enumerate(names):
            self.assertTrue(record(payload(name, repo), start + i * 1000, self.sdir), name)

    def session(self, sid="s1"):
        with open(os.path.join(self.sdir, "sessions", sid + ".json"), encoding="utf-8") as f:
            return json.load(f)


class StateDirTests(unittest.TestCase):
    def test_xdg(self):
        old = os.environ.get("XDG_STATE_HOME")
        os.environ["XDG_STATE_HOME"] = "/x/state"
        try:
            self.assertEqual(state_dir(), "/x/state/herdr-teams")
            del os.environ["XDG_STATE_HOME"]
            self.assertEqual(state_dir(), os.path.expanduser("~/.local/state/herdr-teams"))
        finally:
            if old is not None:
                os.environ["XDG_STATE_HOME"] = old


class RecordTests(StateBase):
    def test_full_run_session_file(self):
        repo = self.repo()
        self.replay(repo)
        s = self.session()
        self.assertEqual(s["kind"], "team")
        self.assertEqual(s["runs"]["a1"]["task"], "USB pin budget")
        self.assertEqual(s["runs"]["a1"]["tokens"], 38)
        self.assertEqual(s["main"]["tokens"], 150)
        self.assertEqual(s["pending"], [])
        self.assertEqual(s["ended"], NOW + 7000)

    def test_pending_matched_by_type(self):
        repo = self.repo()
        self.replay(repo, FULL_RUN[:3])
        other = payload("03_pre_tool_agent", repo, tool_use_id="toolu_9",
                        tool_input={"subagent_type": "tester", "description": "run tests"})
        record(other, NOW + 5000, self.sdir)
        record(payload("04_subagent_start", repo, agent_id="t1", agent_type="tester"),
               NOW + 6000, self.sdir)
        s = self.session()
        self.assertEqual(s["runs"]["t1"]["task"], "run tests")
        self.assertEqual([p["subagent_type"] for p in s["pending"]], ["ulla"])

    def test_step_on_main_and_sub_agent(self):
        repo = self.repo()
        self.replay(repo, FULL_RUN[:5])
        s = self.session()
        self.assertEqual(s["main"]["step"], "starting ulla")
        self.assertEqual(s["runs"]["a1"]["step"], "running pytest -q")

    def test_history_once(self):
        repo = self.repo()
        self.replay(repo, FULL_RUN[:6])
        with open(os.path.join(repo, "docs", "plans", "2026-12-11-daily-limit.md"), "w") as f:
            f.write(DONE_PLAN)
        record(payload("07_stop", repo), NOW + 10_000, self.sdir)
        record(payload("07_stop", repo), NOW + 20_000, self.sdir)
        with open(os.path.join(self.sdir, "history.json"), encoding="utf-8") as f:
            hist = json.load(f)
        self.assertEqual(len(hist), 1)
        self.assertEqual(hist[0]["outcome"], "merged")
        self.assertEqual(hist[0]["feature"], "daily-limit")
        self.assertEqual(hist[0]["project"], "demo")
        self.assertEqual(hist[0]["tokens"], 188)

    def test_routine_kind(self):
        repo = self.repo()
        record(payload("01_session_start", repo, agent_type="general-purpose"), NOW, self.sdir)
        self.assertEqual(self.session()["kind"], "session")

    def test_no_team_returns_false(self):
        d = tempfile.mkdtemp(prefix="teams-noteam-")
        self.addCleanup(shutil.rmtree, d, True)
        os.makedirs(os.path.join(d, ".git"))
        self.assertFalse(record(payload("01_session_start", d), NOW, self.sdir))
        self.assertEqual(os.listdir(self.sdir), [])

    def test_no_session_id_returns_false(self):
        repo = self.repo()
        ev = payload("01_session_start", repo)
        del ev["session_id"]
        self.assertFalse(record(ev, NOW, self.sdir))
        self.assertEqual(os.listdir(self.sdir), [])

    def test_existing_session_outside_team_still_records(self):
        repo = self.repo()
        record(payload("01_session_start", repo), NOW, self.sdir)
        d = tempfile.mkdtemp(prefix="teams-noteam-")
        self.addCleanup(shutil.rmtree, d, True)
        self.assertTrue(record(payload("07_stop", repo, cwd=d), NOW + 1000, self.sdir))
        self.assertEqual(self.session()["last_event"], NOW + 1000)


if __name__ == "__main__":
    unittest.main()
