import json
import os
import unittest

from teams.snapshot import build_snapshot, write_snapshot
from teams.state import record
from tests.helpers import FULL_RUN, payload
from tests.test_state import NOW, StateBase

HOUR = 3_600_000


class SnapshotTests(StateBase):
    def team(self, snap, sid="s1"):
        return next(t for t in snap["teams"] if t["session_id"] == sid)

    def member(self, team, mid):
        return next(m for m in team["members"] if m["id"] == mid)

    def test_full_run_snapshot(self):
        repo = self.repo()
        self.replay(repo, FULL_RUN[:7])
        snap = build_snapshot(self.sdir, NOW + 10_000)
        self.assertEqual(snap["version"], 1)
        self.assertEqual(snap["generated"], NOW + 10_000)
        self.assertEqual(len(snap["teams"]), 1)
        t = snap["teams"][0]
        self.assertEqual(t["kind"], "team")
        self.assertEqual(t["project"], "demo")
        self.assertEqual(t["repo"], repo)
        self.assertEqual(t["branch"], "main")
        self.assertIsNone(t["ended"])
        self.assertEqual(t["tokens"], 188)
        ulla = self.member(t, "ulla")
        self.assertEqual(ulla["status"], "done")
        self.assertEqual(ulla["task"], "USB pin budget")
        self.assertEqual(ulla["tokens"], 38)
        self.assertEqual(ulla["name"], "Ulla")
        self.assertEqual(ulla["role"], "hardware")
        self.assertTrue(ulla["transcript"].endswith("basic.jsonl"))
        borje = self.member(t, "borje")
        self.assertEqual(borje["status"], "waiting")
        self.assertEqual(borje["name"], "Börje")
        self.assertEqual(borje["tokens"], 150)
        self.assertEqual(set(t), {
            "tool", "session_id", "project", "repo", "kind", "started_by", "started", "last_event",
            "ended", "branch", "feature", "phase", "plan", "parts", "checks", "needs_you",
            "finish", "tokens", "members", "outputs"})
        self.assertEqual(set(borje), {"id", "name", "role", "model", "status", "task", "step",
                                      "started", "ended", "tokens", "transcript", "runner"})

    def test_model_null_for_non_host_runner(self):
        repo = self.repo()
        self.replay(repo, FULL_RUN[:2])
        t = build_snapshot(self.sdir, NOW + 5000)["teams"][0]
        self.assertEqual(self.member(t, "ulla")["model"], "sonnet")
        self.assertEqual(self.member(t, "kim")["runner"], "codex")
        self.assertIsNone(self.member(t, "kim")["model"])

    def test_runner_in_snapshot(self):
        repo = self.repo()
        self.replay(repo, FULL_RUN[:2])
        record(payload("04_subagent_start", repo, agent_id="x1", agent_type="Explore"),
               NOW + 3000, self.sdir)
        t = build_snapshot(self.sdir, NOW + 5000)["teams"][0]
        self.assertEqual(t["tool"], "claude")
        self.assertEqual(self.member(t, "borje")["runner"], "host")
        self.assertEqual(self.member(t, "ulla")["runner"], "host")
        self.assertEqual(self.member(t, "Explore")["runner"], "host")
        kim = self.member(t, "kim")
        self.assertEqual(kim["runner"], "codex")
        self.assertIsNone(kim["tokens"])
        self.assertEqual(self.member(t, "ulla")["tokens"], 0)

    def test_antigravity_runner_in_snapshot(self):
        repo = self.repo()
        path = os.path.join(repo, "team", "team.toml")
        with open(path, encoding="utf-8") as f:
            text = f.read()
        with open(path, "w", encoding="utf-8") as f:
            f.write(text.replace('runner = "codex"', 'runner = "antigravity"'))
        self.replay(repo, FULL_RUN[:2])
        t = build_snapshot(self.sdir, NOW + 5000)["teams"][0]
        kim = self.member(t, "kim")
        self.assertEqual(kim["runner"], "antigravity")
        self.assertIsNone(kim["model"])
        self.assertIsNone(kim["tokens"])

    def test_external_runner_as_sub_agent_has_tokens(self):
        repo = self.repo()
        self.replay(repo, FULL_RUN[:2])
        record(payload("04_subagent_start", repo, agent_id="k1", agent_type="kim"),
               NOW + 3000, self.sdir)
        t = build_snapshot(self.sdir, NOW + 5000)["teams"][0]
        self.assertEqual(self.member(t, "kim")["tokens"], 0)

    def test_session_end(self):
        repo = self.repo()
        self.replay(repo)
        t = build_snapshot(self.sdir, NOW + 10_000)["teams"][0]
        self.assertEqual(t["ended"], NOW + 7000)

    def test_idle_members_listed(self):
        repo = self.repo()
        self.replay(repo, FULL_RUN[:2])
        t = build_snapshot(self.sdir, NOW + 5000)["teams"][0]
        ulla = self.member(t, "ulla")
        self.assertEqual(ulla["status"], "idle")
        self.assertEqual(ulla["tokens"], 0)
        self.assertEqual(self.member(t, "borje")["status"], "working")

    def test_unknown_sub_agent_is_helper(self):
        repo = self.repo()
        self.replay(repo, FULL_RUN[:2])
        record(payload("04_subagent_start", repo, agent_id="x1", agent_type="Explore"),
               NOW + 3000, self.sdir)
        t = build_snapshot(self.sdir, NOW + 5000)["teams"][0]
        x = self.member(t, "Explore")
        self.assertEqual((x["name"], x["role"], x["status"]), ("Explore", "helper", "working"))

    def test_plan_fields(self):
        repo = self.repo()
        self.replay(repo, FULL_RUN[:2])
        t = build_snapshot(self.sdir, NOW + 5000)["teams"][0]
        self.assertEqual(t["plan"], "docs/plans/2026-12-11-daily-limit.md")
        self.assertEqual(t["feature"], "daily-limit")
        self.assertEqual(t["phase"], "building")
        self.assertEqual(t["parts"], {"total": 3, "done": 1})
        self.assertEqual(t["checks"], {"review": "pending", "tests": "passed"})
        self.assertEqual(t["needs_you"], {"member": "ulla", "question": "Which USB connector?"})
        self.assertEqual(t["finish"], "pr")

    def test_no_plan_fields_null(self):
        repo = self.repo()
        os.remove(os.path.join(repo, "docs", "plans", "2026-12-11-daily-limit.md"))
        self.replay(repo, FULL_RUN[:2])
        t = build_snapshot(self.sdir, NOW + 5000)["teams"][0]
        for k in ("plan", "feature", "phase", "parts", "checks", "needs_you", "finish"):
            self.assertIsNone(t[k], k)

    def test_detached_head_branch_null(self):
        repo = self.repo()
        with open(os.path.join(repo, ".git", "HEAD"), "w") as f:
            f.write("0123456789abcdef0123456789abcdef01234567\n")
        self.replay(repo, FULL_RUN[:1])
        self.assertIsNone(build_snapshot(self.sdir, NOW)["teams"][0]["branch"])

    def test_worktree_branch(self):
        repo = self.repo()
        gitdir = os.path.join(os.path.dirname(repo), "wt-gitdir")
        os.makedirs(gitdir)
        with open(os.path.join(gitdir, "HEAD"), "w") as f:
            f.write("ref: refs/heads/feat/daily-limit\n")
        os.remove(os.path.join(repo, ".git", "HEAD"))
        os.rmdir(os.path.join(repo, ".git"))
        with open(os.path.join(repo, ".git"), "w") as f:
            f.write("gitdir: " + gitdir + "\n")
        self.replay(repo, FULL_RUN[:1])
        self.assertEqual(build_snapshot(self.sdir, NOW)["teams"][0]["branch"], "feat/daily-limit")

    def test_routine_kind(self):
        repo = self.repo()
        record(payload("01_session_start", repo, agent_type="general-purpose"), NOW, self.sdir)
        self.assertEqual(build_snapshot(self.sdir, NOW)["teams"][0]["kind"], "session")

    def test_old_sessions_dropped(self):
        repo = self.repo()
        self.replay(repo, FULL_RUN[:2], start=NOW - 13 * HOUR)
        record(payload("01_session_start", repo, session_id="s2"), NOW - HOUR, self.sdir)
        snap = build_snapshot(self.sdir, NOW)
        self.assertEqual([t["session_id"] for t in snap["teams"]], ["s2"])

    def test_broken_team_still_records(self):
        repo = self.repo("repo_broken")
        self.replay(repo, FULL_RUN[:2])
        snap = build_snapshot(self.sdir, NOW + 5000)
        self.assertEqual(len(snap["teams"]), 1)
        self.assertEqual(snap["teams"][0]["project"], "demo")

    def test_history_newest_first_capped(self):
        entries = [{"project": "p", "feature": "f%d" % i, "outcome": "merged", "tokens": i,
                    "ended": i, "plan": "x%d.md" % i, "repo": "/r", "session_id": "s"}
                   for i in range(25)]
        with open(os.path.join(self.sdir, "history.json"), "w") as f:
            json.dump(entries, f)
        hist = build_snapshot(self.sdir, NOW)["history"]
        self.assertEqual(len(hist), 20)
        self.assertEqual(hist[0]["feature"], "f24")
        self.assertEqual(set(hist[0]), {"project", "feature", "outcome", "tokens", "ended", "outputs"})

    def test_write_snapshot_atomic_file(self):
        repo = self.repo()
        self.replay(repo, FULL_RUN[:2])
        write_snapshot(self.sdir, NOW + 5000)
        with open(os.path.join(self.sdir, "status.json"), encoding="utf-8") as f:
            snap = json.load(f)
        self.assertEqual(snap["teams"][0]["session_id"], "s1")
        leftovers = [n for n in os.listdir(self.sdir) if n.startswith("status") and n != "status.json"]
        self.assertEqual(leftovers, [])


if __name__ == "__main__":
    unittest.main()
