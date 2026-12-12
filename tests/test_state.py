import json
import os
import shutil
import tempfile
import unittest
from unittest import mock

from teams.snapshot import build_snapshot
from teams.state import normalize, record, state_dir
from tests.helpers import COPILOT_PAYLOADS, COPILOT_RUN, FIXTURES, FULL_RUN, make_repo, payload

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
        # Copilot session logs are read from $COPILOT_HOME: never the real ~/.copilot.
        self.copilot_home = tempfile.mkdtemp(prefix="teams-copilot-")
        self.addCleanup(shutil.rmtree, self.copilot_home, True)
        env = mock.patch.dict(os.environ, {"COPILOT_HOME": self.copilot_home})
        env.start()
        self.addCleanup(env.stop)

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


ADA = "0b6f9e8a-3c1d-4f7a-9e2b-5a1c2d3e4f50"
MAIN_TOKENS = 18877 + 198
ADA_TOKENS = 13579 + 94


class CopilotTests(StateBase):
    def events(self, sid="c1", name="ada"):
        """Copy the Copilot session log fixture to $COPILOT_HOME, sub-agent named `name`."""
        d = os.path.join(self.copilot_home, "session-state", sid)
        os.makedirs(d, exist_ok=True)
        with open(os.path.join(FIXTURES, "copilot_events.jsonl"), encoding="utf-8") as f:
            text = f.read().replace('"agentName": "ada"', '"agentName": "%s"' % name)
        path = os.path.join(d, "events.jsonl")
        with open(path, "w", encoding="utf-8") as f:
            f.write(text)
        return path

    def snap_member(self, mid, now=NOW + 10_000):
        t = build_snapshot(self.sdir, now)["teams"][0]
        return t, next(m for m in t["members"] if m["id"] == mid)

    def test_copilot_tokens_from_session_log(self):
        repo = self.repo()
        self.events()
        self.replay_copilot(repo, COPILOT_RUN[:7])
        s = self.session("c1")
        self.assertEqual(s["copilot_usage"], {"": MAIN_TOKENS, ADA: ADA_TOKENS})
        self.assertEqual(s["copilot_agents"], {ADA: "ada"})
        t, borje = self.snap_member("borje")
        self.assertEqual(t["tokens"], MAIN_TOKENS + ADA_TOKENS)
        self.assertEqual(borje["tokens"], MAIN_TOKENS)
        self.assertIsNone(borje["transcript"])
        _, ulla = self.snap_member("ulla")  # ran as ca1, log names only "ada"
        self.assertEqual(ulla["tokens"], 0)
        self.assertIsNone(ulla["transcript"])
        _, kim = self.snap_member("kim")
        self.assertIsNone(kim["tokens"])

    def test_copilot_sub_agent_tokens_by_agent_id(self):
        repo = self.repo()
        self.events()
        for i, name in enumerate(COPILOT_RUN[:7]):
            ev = payload(name, repo, payloads=COPILOT_PAYLOADS)
            if "agent_id" in ev:
                ev["agent_id"] = ADA
            record(ev, NOW + i * 1000, self.sdir, tool="copilot")
        _, ulla = self.snap_member("ulla")
        self.assertEqual(ulla["tokens"], ADA_TOKENS)
        t, borje = self.snap_member("borje")
        self.assertEqual(borje["tokens"], MAIN_TOKENS)
        self.assertEqual(t["tokens"], MAIN_TOKENS + ADA_TOKENS)

    def test_copilot_sub_agent_tokens_by_name(self):
        repo = self.repo()
        self.events(name="ulla")
        self.replay_copilot(repo, COPILOT_RUN[:7])
        _, ulla = self.snap_member("ulla")
        self.assertEqual(ulla["tokens"], ADA_TOKENS)
        t, borje = self.snap_member("borje")
        self.assertEqual(borje["tokens"], MAIN_TOKENS)
        self.assertEqual(t["tokens"], MAIN_TOKENS + ADA_TOKENS)

    def test_copilot_tokens_not_counted_twice(self):
        repo = self.repo()
        self.events(name="ulla")
        self.replay_copilot(repo, COPILOT_RUN[:7])
        # a second ulla run that the log does not know by id: still one share by name
        record(payload("04_subagent_start", repo, payloads=COPILOT_PAYLOADS, agent_id="ca2"),
               NOW + 8000, self.sdir, tool="copilot")
        t, ulla = self.snap_member("ulla")
        self.assertEqual(ulla["tokens"], ADA_TOKENS)
        self.assertEqual(t["tokens"], MAIN_TOKENS + ADA_TOKENS)

    def test_copilot_recount_throttle_and_cursor(self):
        repo = self.repo()
        path = self.events()
        self.replay_copilot(repo, COPILOT_RUN[:3])  # PreToolUse at NOW+2000 counts
        self.assertEqual(self.session("c1")["copilot_usage"][""], MAIN_TOKENS)
        with open(path, "a", encoding="utf-8") as f:
            f.write('{"type": "session.usage_record", "data": {"usage": '
                    '{"inputTokens": 10, "outputTokens": 5, "cacheReadTokens": 4}}}\n')
        tool = payload("03_pre_tool_bash", repo, payloads=COPILOT_PAYLOADS)
        record(tool, NOW + 10_000, self.sdir, tool="copilot")  # within 15 s: no recount
        self.assertEqual(self.session("c1")["copilot_usage"][""], MAIN_TOKENS)
        record(tool, NOW + 17_000, self.sdir, tool="copilot")  # 15 s later: recount
        self.assertEqual(self.session("c1")["copilot_usage"][""], MAIN_TOKENS + 11)
        record(payload("07_stop", repo, payloads=COPILOT_PAYLOADS), NOW + 18_000, self.sdir,
               tool="copilot")  # Stop always recounts; nothing new, nothing counted twice
        s = self.session("c1")
        self.assertEqual(s["copilot_usage"], {"": MAIN_TOKENS + 11, ADA: ADA_TOKENS})
        self.assertEqual(s["copilot_cursor"]["offset"], os.path.getsize(path))

    def test_copilot_missing_log(self):
        repo = self.repo()
        self.replay_copilot(repo)
        s = self.session("c1")
        self.assertEqual((s["copilot_usage"], s["copilot_agents"]), ({}, {}))
        t, borje = self.snap_member("borje")
        self.assertEqual((t["tokens"], borje["tokens"]), (0, 0))

    def test_copilot_home_default(self):
        from teams.state import copilot_events_path
        with mock.patch.dict(os.environ, {"COPILOT_HOME": ""}):
            self.assertEqual(copilot_events_path("c1"), os.path.expanduser(
                "~/.copilot/session-state/c1/events.jsonl"))
        self.assertEqual(copilot_events_path("c1"), os.path.join(
            self.copilot_home, "session-state", "c1", "events.jsonl"))
        for bad in ("..", ".", "a/b", "", "x" * 200):
            self.assertIsNone(copilot_events_path(bad))

    def test_claude_session_has_no_copilot_counts(self):
        repo = self.repo()
        self.replay(repo, FULL_RUN[:7])
        self.assertNotIn("copilot_usage", self.session())

    def replay_copilot(self, repo, names=COPILOT_RUN, start=NOW):
        for i, name in enumerate(names):
            ev = payload(name, repo, payloads=COPILOT_PAYLOADS)
            self.assertTrue(record(ev, start + i * 1000, self.sdir, tool="copilot"), name)

    def test_copilot_members_show_copilot_model(self):
        repo = self.repo()
        self.replay_copilot(repo, COPILOT_RUN[:2])
        t = build_snapshot(self.sdir, NOW + 10_000)["teams"][0]
        self.assertTrue(t["members"])
        tiers = {"borje": "claude-opus-5.5", "ulla": "claude-sonnet-5.5"}
        for m in t["members"]:
            if m["id"] in tiers:
                self.assertEqual(m["model"], tiers[m["id"]], m["id"])
            else:
                self.assertIsNone(m["model"], m["id"])

    def test_copilot_payloads(self):
        repo = self.repo()
        self.replay_copilot(repo, COPILOT_RUN[:7])
        s = self.session("c1")
        self.assertEqual(s["tool"], "copilot")
        run = s["runs"]["ca1"]
        self.assertEqual(run["type"], "ulla")
        self.assertEqual(run["status"], "done")
        self.assertEqual(run["ended"], NOW + 5000)
        self.assertNotIn("subagents", run.get("transcript") or "")
        self.assertEqual(s["main"]["status"], "waiting")
        self.assertEqual(s["main"]["step"], "running git status")
        self.assertEqual(s["main_type"], "borje")
        self.assertEqual(s["kind"], "team")
        t = build_snapshot(self.sdir, NOW + 10_000)["teams"][0]
        self.assertEqual(t["tool"], "copilot")
        self.assertEqual(t["kind"], "team")
        # no session log in $COPILOT_HOME: tokens count as 0, like Claude without usage
        self.assertEqual(t["tokens"], 0)
        borje = next(m for m in t["members"] if m["id"] == "borje")
        self.assertEqual((borje["name"], borje["status"]), ("Börje", "waiting"))
        self.assertEqual(borje["tokens"], 0)
        self.assertIsNone(borje["transcript"])
        self.assertNotIn("main", [m["id"] for m in t["members"]])
        ulla = next(m for m in t["members"] if m["id"] == "ulla")
        self.assertEqual(ulla["status"], "done")
        self.assertEqual(ulla["tokens"], 0)
        self.assertIsNone(ulla["transcript"])
        kim = next(m for m in t["members"] if m["id"] == "kim")
        self.assertIsNone(kim["tokens"])

    def test_copilot_session_end(self):
        repo = self.repo()
        self.replay_copilot(repo)
        s = self.session("c1")
        self.assertEqual(s["ended"], NOW + 7000)
        self.assertEqual(s["main"]["status"], "done")

    def test_copilot_history_tokens(self):
        repo = self.repo()
        self.events()
        self.replay_copilot(repo, COPILOT_RUN[:6])
        with open(os.path.join(repo, "docs", "plans", "2026-12-11-daily-limit.md"), "w") as f:
            f.write(DONE_PLAN)
        record(payload("07_stop", repo, payloads=COPILOT_PAYLOADS), NOW + 10_000, self.sdir,
               tool="copilot")
        with open(os.path.join(self.sdir, "history.json"), encoding="utf-8") as f:
            hist = json.load(f)
        self.assertEqual(len(hist), 1)
        self.assertEqual(hist[0]["tokens"], MAIN_TOKENS + ADA_TOKENS)

    def test_claude_session_tool(self):
        repo = self.repo()
        self.replay(repo, FULL_RUN[:1])
        self.assertEqual(self.session()["tool"], "claude")
        self.assertEqual(build_snapshot(self.sdir, NOW)["teams"][0]["tool"], "claude")

    def test_normalize_copilot(self):
        ev = normalize({"hook_event_name": "SubagentStart", "session_id": "c1",
                        "timestamp": "2026-12-11T10:00:03.000Z", "cwd": "/r",
                        "agent_id": "x", "agent_name": "ulla",
                        "tool_input": '{"command": "ls"}'}, "copilot")
        self.assertNotIn("timestamp", ev)
        self.assertEqual(ev["agent_type"], "ulla")
        self.assertNotIn("transcript_path", ev)
        self.assertEqual(ev["tool_input"], {"command": "ls"})
        kept = normalize({"agent_type": "kim", "agent_name": "ulla"}, "copilot")
        self.assertEqual(kept["agent_type"], "kim")
        generic = normalize({"agent_type": "custom", "agent_name": "ulla"}, "copilot")
        self.assertEqual(generic["agent_type"], "ulla")

    def test_normalize_claude_untouched(self):
        ev = {"hook_event_name": "Stop", "session_id": "s1", "agent_name": "x",
              "timestamp": "t"}
        self.assertEqual(normalize(ev, "claude"), ev)

    def test_camelcase_payload(self):
        repo = self.repo()
        ev = {"sessionId": "c2", "timestamp": 1_800_000_000_000, "cwd": repo,
              "toolName": "bash", "toolArgs": '{"command": "ls"}',
              "agentId": "x1", "agentType": "ulla", "parentAgentId": "root",
              "transcriptPath": "/t/x.jsonl"}
        n = normalize(ev, "copilot")
        self.assertEqual(n, {"session_id": "c2", "cwd": repo, "tool_name": "bash",
                             "tool_input": {"command": "ls"}, "agent_id": "x1",
                             "agent_type": "ulla", "parent_agent_id": "root",
                             "transcript_path": "/t/x.jsonl"})
        self.assertTrue(record({"sessionId": "c2", "timestamp": 1_800_000_000_000,
                                "cwd": repo, "source": "startup"}, NOW, self.sdir,
                               tool="copilot"))
        self.assertTrue(record(ev, NOW + 1000, self.sdir, tool="copilot"))
        s = self.session("c2")
        self.assertEqual(s["tool"], "copilot")
        self.assertEqual(s["main"]["status"], "waiting")
        self.assertEqual(s["last_event"], NOW + 1000)
        self.assertEqual(normalize({"sessionId": "c3", "hookEventName": "Stop"}, "copilot"),
                         {"session_id": "c3", "hook_event_name": "Stop"})

    def test_subagent_event_without_agent_id_does_not_set_main_type(self):
        repo = self.repo()
        self.replay_copilot(repo, COPILOT_RUN[:2])
        ev = payload("04_subagent_start", repo, payloads=COPILOT_PAYLOADS)
        del ev["agent_id"]
        record(ev, NOW + 5000, self.sdir, tool="copilot")
        s = self.session("c1")
        self.assertEqual((s["main_type"], s["kind"]), ("borje", "team"))

    def test_after_runs_under_same_lock(self):
        import fcntl
        repo = self.repo()
        held = []

        def after():
            with open(os.path.join(self.sdir, "lock"), "a") as f:
                try:
                    fcntl.flock(f, fcntl.LOCK_EX | fcntl.LOCK_NB)
                    held.append(False)
                    fcntl.flock(f, fcntl.LOCK_UN)
                except BlockingIOError:
                    held.append(True)
        self.assertTrue(record(payload("01_session_start", repo), NOW, self.sdir, after=after))
        self.assertEqual(held, [True])

    def test_claude_session_without_agent_type_not_leader(self):
        repo = self.repo()
        ev = payload("01_session_start", repo)
        del ev["agent_type"]
        record(ev, NOW, self.sdir)
        s = self.session()
        self.assertEqual((s["main_type"], s["kind"]), (None, "session"))


SUB_PAYLOADS = os.path.join(FIXTURES, "payloads_copilot_sub")
SUB_RUN = [("01_session_start", "SessionStart"), ("02_user_prompt", "UserPromptSubmit"),
           ("03_subagent_start", "SubagentStart"), ("04_sub_user_prompt", "UserPromptSubmit"),
           ("05_sub_pre_tool", "PreToolUse"), ("06_subagent_stop", "SubagentStop")]


class CopilotSubagentTests(StateBase):
    """Copilot sub-agents fire hooks under their own session id (= agent_id)."""

    def sub(self, name, repo, **overrides):
        return payload(name, repo, payloads=SUB_PAYLOADS, **overrides)

    def replay_sub(self, repo, steps=SUB_RUN, start=NOW):
        for i, (name, event) in enumerate(steps):
            self.assertTrue(record(self.sub(name, repo), start + i * 1000, self.sdir,
                                   tool="copilot", event_name=event), name)

    def sessions(self):
        return sorted(os.listdir(os.path.join(self.sdir, "sessions")))

    def test_one_team_with_sub_agent_run(self):
        repo = self.repo()
        self.replay_sub(repo)
        self.assertEqual(self.sessions(), ["m1.json"])
        s = self.session("m1")
        self.assertEqual(set(s["runs"]), {"sa1"})
        run = s["runs"]["sa1"]
        self.assertEqual(run["type"], "ada")
        self.assertEqual(run["status"], "done")
        self.assertEqual(run["ended"], NOW + 5000)
        self.assertEqual(run["step"], "running ls")
        teams = build_snapshot(self.sdir, NOW + 10_000)["teams"]
        self.assertEqual([t["session_id"] for t in teams], ["m1"])
        ada = next(m for m in teams[0]["members"] if m["id"] == "ada")
        self.assertEqual(ada["status"], "done")

    def test_sub_agent_running_status_and_task(self):
        repo = self.repo()
        self.replay_sub(repo, SUB_RUN[:4])
        run = self.session("m1")["runs"]["sa1"]
        self.assertEqual(run["status"], "working")
        self.assertEqual(run["task"], "Count the files in the repo root")

    def test_sub_agent_prompt_keeps_parent_turn(self):
        repo = self.repo()
        self.replay_sub(repo, SUB_RUN[:3])
        s = self.session("m1")
        turn, main_status = s["main"]["turn_started_at"], s["main"]["status"]
        s["pending"] = [{"tool_use_id": "t9", "subagent_type": "kim", "description": "x"}]
        with open(os.path.join(self.sdir, "sessions", "m1.json"), "w", encoding="utf-8") as f:
            json.dump(s, f)
        record(self.sub("04_sub_user_prompt", repo), NOW + 9000, self.sdir, tool="copilot",
               event_name="UserPromptSubmit")
        s = self.session("m1")
        self.assertEqual(s["main"]["turn_started_at"], turn)
        self.assertEqual(s["main"]["status"], main_status)
        self.assertEqual(len(s["pending"]), 1)

    def test_payload_event_name_wins_over_flag(self):
        repo = self.repo()
        self.replay_sub(repo, SUB_RUN[:2])
        record(self.sub("02_user_prompt", repo, hook_event_name="Stop"), NOW + 5000,
               self.sdir, tool="copilot", event_name="UserPromptSubmit")
        self.assertEqual(self.session("m1")["main"]["status"], "waiting")

    def test_no_event_name_no_flag_changes_no_run(self):
        repo = self.repo()
        self.replay_sub(repo, SUB_RUN[:2])
        record(self.sub("03_subagent_start", repo), NOW + 5000, self.sdir, tool="copilot")
        self.assertEqual(self.session("m1")["runs"], {})

    def test_nested_sub_agent_resolves_to_root(self):
        repo = self.repo()
        self.replay_sub(repo, SUB_RUN[:4])
        record(self.sub("03_subagent_start", repo, agent_id="sa2", agentName="ulla",
                        parent_agent_id="sa1", sessionId="sa1"),
               NOW + 6000, self.sdir, tool="copilot", event_name="SubagentStart")
        record(self.sub("05_sub_pre_tool", repo, agent_id="sa2", session_id="sa2",
                        parent_agent_id="sa1"),
               NOW + 7000, self.sdir, tool="copilot", event_name="PreToolUse")
        self.assertEqual(self.sessions(), ["m1.json"])
        s = self.session("m1")
        self.assertEqual(set(s["runs"]), {"sa1", "sa2"})
        self.assertEqual(s["runs"]["sa2"]["type"], "ulla")
        self.assertEqual(s["runs"]["sa2"]["step"], "running ls")

    def test_unknown_parent_keyed_by_parent_id(self):
        repo = self.repo()
        record(self.sub("04_sub_user_prompt", repo, parent_agent_id="m9"), NOW, self.sdir,
               tool="copilot", event_name="UserPromptSubmit")
        self.assertEqual(self.sessions(), ["m9.json"])
        s = self.session("m9")
        self.assertEqual(set(s["runs"]), {"sa1"})
        self.assertNotIn("turn_started_at", s["main"])

    def test_sub_agent_session_end_does_not_end_parent(self):
        repo = self.repo()
        self.replay_sub(repo, SUB_RUN[:4])
        record(self.sub("04_sub_user_prompt", repo, hook_event_name="SessionEnd"),
               NOW + 6000, self.sdir, tool="copilot")
        s = self.session("m1")
        self.assertIsNone(s["ended"])
        self.assertIsNone(s["main"]["ended"])
        self.assertEqual(s["runs"]["sa1"]["status"], "done")

    def test_sub_agent_stop_does_not_touch_main(self):
        repo = self.repo()
        self.replay_sub(repo, SUB_RUN[:4])
        record(self.sub("04_sub_user_prompt", repo, hook_event_name="Stop"),
               NOW + 6000, self.sdir, tool="copilot")
        s = self.session("m1")
        self.assertEqual(s["main"]["status"], "working")

    def test_damaged_aliases_do_not_block_recording(self):
        repo = self.repo()
        self.replay_sub(repo, SUB_RUN[:2])
        apath = os.path.join(self.sdir, "aliases.json")
        with open(apath, "w", encoding="utf-8") as f:
            f.write('{"x1": {"session": "m1", "at": "soon"}, "x2": {"session": "m1", '
                    '"at": 1e400}, "x3": {"session": "m1", "at": true}, "x4": 5, '
                    '"x5": {"session": "m1", "at": %d}, "x6": {"session": "m1"}}' % NOW)
        self.assertTrue(record(self.sub("03_subagent_start", repo), NOW + 2000, self.sdir,
                               tool="copilot", event_name="SubagentStart"))
        self.assertEqual(set(self.session("m1")["runs"]), {"sa1"})
        with open(apath, encoding="utf-8") as f:
            self.assertEqual(set(json.load(f)), {"x5", "sa1"})

    def test_invalid_parent_dropped(self):
        repo = self.repo()
        self.replay_sub(repo, SUB_RUN[:2])
        for bad in ("../m1", "", 5, ["m1"], "a/b"):
            self.assertFalse(record(self.sub("04_sub_user_prompt", repo, parent_agent_id=bad),
                                    NOW + 3000, self.sdir, tool="copilot",
                                    event_name="UserPromptSubmit"), bad)
        self.assertEqual(self.sessions(), ["m1.json"])
        self.assertEqual(self.session("m1")["runs"], {})

    def test_generic_agent_type_uses_agent_name(self):
        for generic in ("general-purpose", "custom", "agent"):
            ev = normalize({"agent_type": generic, "agentName": "ada"}, "copilot")
            self.assertEqual(ev["agent_type"], "ada", generic)
        self.assertEqual(normalize({"agent_type": "kim", "agent_name": "ada"},
                                   "copilot")["agent_type"], "kim")
        self.assertEqual(normalize({"agent_type": "general-purpose"}, "copilot")["agent_type"],
                         "general-purpose")

    def test_generic_run_type_upgraded_by_name(self):
        repo = self.repo()
        self.replay_sub(repo, SUB_RUN[:2])
        record(self.sub("04_sub_user_prompt", repo), NOW + 3000, self.sdir, tool="copilot",
               event_name="UserPromptSubmit")
        self.assertEqual(self.session("m1")["runs"]["sa1"]["type"], "general-purpose")
        record(self.sub("03_subagent_start", repo), NOW + 4000, self.sdir, tool="copilot",
               event_name="SubagentStart")
        self.assertEqual(self.session("m1")["runs"]["sa1"]["type"], "ada")

    def test_unprompted_empty_copilot_session_hidden(self):
        repo = self.repo()
        self.replay_sub(repo, SUB_RUN[:1])
        record(self.sub("01_session_start", repo, session_id="manualtest"), NOW, self.sdir,
               tool="copilot")
        self.assertEqual(build_snapshot(self.sdir, NOW + 1000)["teams"], [])
        self.replay_sub(repo, SUB_RUN[1:2], start=NOW + 2000)
        teams = build_snapshot(self.sdir, NOW + 3000)["teams"]
        self.assertEqual([t["session_id"] for t in teams], ["m1"])

    def test_session_with_runs_shown_without_prompt(self):
        repo = self.repo()
        record(self.sub("04_sub_user_prompt", repo, parent_agent_id="m9"), NOW, self.sdir,
               tool="copilot", event_name="UserPromptSubmit")
        teams = build_snapshot(self.sdir, NOW + 1000)["teams"]
        self.assertEqual([t["session_id"] for t in teams], ["m9"])

    def test_initial_prompt_counts_as_prompt(self):
        repo = self.repo()
        record(self.sub("01_session_start", repo, initial_prompt="count files"), NOW,
               self.sdir, tool="copilot")
        teams = build_snapshot(self.sdir, NOW + 1000)["teams"]
        self.assertEqual([t["session_id"] for t in teams], ["m1"])


if __name__ == "__main__":
    unittest.main()


def post_bash(repo, command, stdout="", stderr="", **kw):
    ev = {"session_id": "s1", "cwd": repo, "hook_event_name": "PostToolUse", "tool_name": "Bash",
          "tool_use_id": "toolu_p", "tool_input": {"command": command},
          "tool_response": {"stdout": stdout, "stderr": stderr}}
    ev.update(kw)
    return ev


PR_OUT = "https://github.com/o/r/pull/7\n"


class OutputTests(StateBase):
    def test_outputs_recorded_with_member_and_plan(self):
        repo = self.repo()
        self.replay(repo, FULL_RUN[:5])
        record(post_bash(repo, "gh pr create -t x", PR_OUT), NOW + 6000, self.sdir)
        record(post_bash(repo, "git commit -m y", "[b 1234567] feat: y\n", agent_id="a1", agent_type="ulla"),
               NOW + 7000, self.sdir)
        outs = self.session()["outputs"]
        self.assertEqual([(o["kind"], o["by"], o["t"]) for o in outs],
                         [("pr", "borje", NOW + 6000), ("commit", "ulla", NOW + 7000)])
        self.assertEqual({o["plan"] for o in outs}, {"docs/plans/2026-12-11-daily-limit.md"})

    def test_same_output_once(self):
        repo = self.repo()
        self.replay(repo, FULL_RUN[:2])
        for i in range(3):
            record(post_bash(repo, "gh pr create", PR_OUT), NOW + 5000 + i, self.sdir)
        self.assertEqual(len(self.session()["outputs"]), 1)

    def test_outputs_capped(self):
        repo = self.repo()
        self.replay(repo, FULL_RUN[:2])
        for i in range(120):
            record(post_bash(repo, "git commit -m x", f"[b {i:07x}] c{i}\n"), NOW + 5000 + i, self.sdir)
        outs = self.session()["outputs"]
        self.assertEqual(len(outs), 100)
        self.assertEqual(outs[-1]["label"], f"{119:07x} c119")

    def test_post_tool_use_without_output_changes_nothing(self):
        repo = self.repo()
        self.replay(repo, FULL_RUN[:2])
        before = self.session()
        record(post_bash(repo, "ls"), NOW + 5000, self.sdir)
        after = self.session()
        self.assertNotIn("outputs", after)
        self.assertEqual(after["main"], before["main"])

    def test_snapshot_lists_outputs_with_member_names(self):
        repo = self.repo()
        self.replay(repo, FULL_RUN[:5])
        record(post_bash(repo, "git commit -m y", "[b 1234567] feat: y\n", agent_id="a1", agent_type="ulla"),
               NOW + 6000, self.sdir)
        record(post_bash(repo, "gh pr create", PR_OUT), NOW + 7000, self.sdir)
        team = build_snapshot(self.sdir, NOW + 8000)["teams"][0]
        self.assertEqual([(o["kind"], o["by"], o["url"]) for o in team["outputs"]],
                         [("pr", "Börje", "https://github.com/o/r/pull/7"), ("commit", "Ulla", None)])

    def test_snapshot_shows_only_the_current_plans_outputs(self):
        repo = self.repo()
        self.replay(repo, FULL_RUN[:2])
        record(post_bash(repo, "gh pr create", PR_OUT), NOW + 5000, self.sdir)
        plan = os.path.join(repo, "docs", "plans", "2026-12-11-daily-limit.md")
        os.replace(plan, plan.replace("daily-limit", "next"))
        record(post_bash(repo, "gh pr create", "https://github.com/o/r/pull/8\n"), NOW + 6000, self.sdir)
        team = build_snapshot(self.sdir, NOW + 7000)["teams"][0]
        self.assertEqual([o["label"] for o in team["outputs"]], ["r #8"])

    def test_history_keeps_the_features_outputs(self):
        repo = self.repo()
        self.replay(repo, FULL_RUN[:6])
        record(post_bash(repo, "gh pr create", PR_OUT), NOW + 9000, self.sdir)
        with open(os.path.join(repo, "docs", "plans", "2026-12-11-daily-limit.md"), "w") as f:
            f.write(DONE_PLAN)
        record(payload("07_stop", repo), NOW + 10_000, self.sdir)
        hist = build_snapshot(self.sdir, NOW + 11_000)["history"]
        self.assertEqual([(o["kind"], o["label"], o["by"]) for o in hist[0]["outputs"]],
                         [("pr", "r #7", "Börje")])

    def test_copilot_tool_result(self):
        ev = normalize({"sessionId": "s1", "hookEventName": "PostToolUse", "toolName": "bash",
                        "toolArgs": '{"command": "gh pr create"}',
                        "toolResult": {"resultType": "success", "textResultForLlm": PR_OUT}}, "copilot")
        self.assertEqual(ev["tool_response"]["textResultForLlm"], PR_OUT)

    def test_output_after_the_plan_is_done_belongs_to_that_feature(self):
        repo = self.repo()
        self.replay(repo, FULL_RUN[:2])
        with open(os.path.join(repo, "docs", "plans", "2026-12-11-daily-limit.md"), "w") as f:
            f.write(DONE_PLAN)
        record(post_bash(repo, "gh pr create", PR_OUT), NOW + 5000, self.sdir)
        team = build_snapshot(self.sdir, NOW + 6000)["teams"][0]
        self.assertEqual([o["label"] for o in team["outputs"]], ["r #7"])
        record(payload("07_stop", repo), NOW + 7000, self.sdir)
        snap = build_snapshot(self.sdir, NOW + 8000)
        self.assertEqual([o["label"] for o in snap["history"][0]["outputs"]], ["r #7"])
        self.assertEqual(snap["teams"][0]["outputs"], [])
        # After the history entry, new output belongs to no plan.
        record(post_bash(repo, "gh pr create", "https://github.com/o/r/pull/8\n"), NOW + 9000, self.sdir)
        team = build_snapshot(self.sdir, NOW + 10_000)["teams"][0]
        self.assertEqual([o["label"] for o in team["outputs"]], ["r #8"])

    def test_post_tool_use_without_output_writes_nothing(self):
        repo = self.repo()
        self.replay(repo, FULL_RUN[:2])
        path = os.path.join(self.sdir, "sessions", "s1.json")
        before = os.stat(path).st_mtime_ns
        self.assertFalse(record(post_bash(repo, "ls", "a\nb\n"), NOW + 5000, self.sdir))
        self.assertEqual(os.stat(path).st_mtime_ns, before)
