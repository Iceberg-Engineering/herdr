import json
import os
import shutil
import tempfile
import unittest

from teams.state import record, state_dir
from tests.helpers import FIXTURES, FULL_RUN, make_repo, payload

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


class LiveTokenTests(StateBase):
    def test_sub_agent_tokens_live_before_stop(self):
        repo = self.repo()
        tdir = tempfile.mkdtemp(prefix="teams-proj-")
        self.addCleanup(shutil.rmtree, tdir, True)
        main_tp = os.path.join(tdir, "s1.jsonl")
        shutil.copy(os.path.join(FIXTURES, "transcripts", "main.jsonl"), main_tp)
        sub = os.path.join(tdir, "s1", "subagents", "agent-a1.jsonl")
        os.makedirs(os.path.dirname(sub))
        shutil.copy(os.path.join(FIXTURES, "transcripts", "basic.jsonl"), sub)
        for i, name in enumerate(FULL_RUN[:5]):
            record(payload(name, repo, transcript_path=main_tp), NOW + i * 1000, self.sdir)
        run = self.session()["runs"]["a1"]
        self.assertEqual(run["transcript"], sub)
        self.assertEqual(run["status"], "working")
        self.assertEqual(run["tokens"], 38)

    def test_sub_agent_recount_throttled(self):
        repo = self.repo()
        tdir = tempfile.mkdtemp(prefix="teams-proj-")
        self.addCleanup(shutil.rmtree, tdir, True)
        main_tp = os.path.join(tdir, "s1.jsonl")
        sub = os.path.join(tdir, "s1", "subagents", "agent-a1.jsonl")
        os.makedirs(os.path.dirname(sub))
        shutil.copy(os.path.join(FIXTURES, "transcripts", "basic.jsonl"), sub)
        for i, name in enumerate(FULL_RUN[:5]):
            record(payload(name, repo, transcript_path=main_tp), NOW + i * 1000, self.sdir)
        with open(sub, "a") as f:
            f.write('{"type": "assistant", "message": {"id": "msg_9", "usage": '
                    '{"input_tokens": 100, "output_tokens": 0}}}\n')
        bash = payload("05_pre_tool_bash_a1", repo, transcript_path=main_tp)
        record(bash, NOW + 5000, self.sdir)
        self.assertEqual(self.session()["runs"]["a1"]["tokens"], 38)
        record(bash, NOW + 4000 + 15_000, self.sdir)
        self.assertEqual(self.session()["runs"]["a1"]["tokens"], 138)


class OutOfOrderTests(StateBase):
    def test_late_pre_tool_use_after_subagent_stop(self):
        repo = self.repo()
        for i, name in enumerate(["01_session_start", "02_user_prompt", "03_pre_tool_agent",
                                  "04_subagent_start", "06_subagent_stop",
                                  "05_pre_tool_bash_a1"]):
            record(payload(name, repo), NOW + i * 1000, self.sdir)
        run = self.session()["runs"]["a1"]
        self.assertEqual(run["status"], "done")
        self.assertEqual(run["ended"], NOW + 4000)

    def test_late_pre_tool_use_keeps_single_done_run(self):
        repo = self.repo()
        self.replay(repo, FULL_RUN[:6])
        record(payload("05_pre_tool_bash_a1", repo), NOW + 9000, self.sdir)
        self.assertEqual(list(self.session()["runs"]), ["a1"])
        self.assertEqual(self.session()["runs"]["a1"]["status"], "done")

    def test_older_main_event_does_not_override_stop(self):
        repo = self.repo()
        self.replay(repo, FULL_RUN[:2])
        record(payload("07_stop", repo), NOW + 10_000, self.sdir)
        late = payload("05_pre_tool_bash_a1", repo)
        del late["agent_id"]
        late["agent_type"] = "borje"
        record(late, NOW + 9000, self.sdir)
        self.assertEqual(self.session()["main"]["status"], "waiting")

    def test_newer_main_event_still_applies(self):
        repo = self.repo()
        self.replay(repo, FULL_RUN[:2])
        record(payload("07_stop", repo), NOW + 10_000, self.sdir)
        record(payload("02_user_prompt", repo), NOW + 11_000, self.sdir)
        self.assertEqual(self.session()["main"]["status"], "working")


class PendingTests(StateBase):
    def test_subagent_start_before_agent_pre_tool_use(self):
        repo = self.repo()
        for i, name in enumerate(["01_session_start", "02_user_prompt",
                                  "04_subagent_start", "03_pre_tool_agent"]):
            record(payload(name, repo), NOW + i * 1000, self.sdir)
        s = self.session()
        self.assertEqual(s["runs"]["a1"]["task"], "USB pin budget")
        self.assertEqual(s["pending"], [])

    def test_missing_subagent_type_matches_general_purpose(self):
        repo = self.repo()
        self.replay(repo, FULL_RUN[:2])
        record(payload("03_pre_tool_agent", repo,
                       tool_input={"description": "look around", "prompt": "x"}),
               NOW + 3000, self.sdir)
        record(payload("04_subagent_start", repo, agent_id="g1", agent_type="general-purpose"),
               NOW + 4000, self.sdir)
        s = self.session()
        self.assertEqual(s["runs"]["g1"]["task"], "look around")
        self.assertEqual(s["pending"], [])

    def test_pending_cleared_on_stop(self):
        repo = self.repo()
        self.replay(repo, FULL_RUN[:3])
        self.assertEqual(len(self.session()["pending"]), 1)
        record(payload("07_stop", repo), NOW + 5000, self.sdir)
        self.assertEqual(self.session()["pending"], [])

    def test_pending_cleared_on_user_prompt(self):
        repo = self.repo()
        self.replay(repo, FULL_RUN[:3])
        record(payload("02_user_prompt", repo), NOW + 5000, self.sdir)
        self.assertEqual(self.session()["pending"], [])


class TurnScopeTests(StateBase):
    def test_late_agent_pre_tool_use_after_subagent_stop(self):
        repo = self.repo()
        for i, name in enumerate(["01_session_start", "02_user_prompt", "04_subagent_start",
                                  "06_subagent_stop", "03_pre_tool_agent"]):
            record(payload(name, repo), NOW + i * 1000, self.sdir)
        s = self.session()
        self.assertEqual(s["runs"]["a1"]["task"], "USB pin budget")
        self.assertEqual(s["runs"]["a1"]["status"], "done")
        self.assertEqual(s["pending"], [])

    def test_task_less_run_from_previous_turn_not_filled(self):
        repo = self.repo()
        for i, name in enumerate(["01_session_start", "02_user_prompt", "04_subagent_start",
                                  "06_subagent_stop", "07_stop"]):
            record(payload(name, repo), NOW + i * 1000, self.sdir)
        record(payload("02_user_prompt", repo), NOW + 10_000, self.sdir)
        record(payload("03_pre_tool_agent", repo), NOW + 11_000, self.sdir)
        s = self.session()
        self.assertIsNone(s["runs"]["a1"]["task"])
        self.assertEqual([p["description"] for p in s["pending"]], ["USB pin budget"])

    def test_stale_stop_keeps_pending(self):
        repo = self.repo()
        self.replay(repo, FULL_RUN[:3])
        record(payload("07_stop", repo), NOW + 1500, self.sdir)
        s = self.session()
        self.assertEqual(len(s["pending"]), 1)
        self.assertEqual(s["main"]["status"], "working")

    def test_stale_user_prompt_keeps_pending_and_turn(self):
        repo = self.repo()
        self.replay(repo, FULL_RUN[:3])
        record(payload("02_user_prompt", repo), NOW + 500, self.sdir)
        s = self.session()
        self.assertEqual(len(s["pending"]), 1)
        self.assertEqual(s["main"]["turn_started_at"], NOW + 1000)


if __name__ == "__main__":
    unittest.main()
