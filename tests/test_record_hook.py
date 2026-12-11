import fcntl
import json
import os
import shutil
import stat
import subprocess
import tempfile
import time
import unittest

from tests.helpers import make_repo, payload

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
RECORD = os.path.join(ROOT, "plugin", "bin", "record.py")
HOOKS = os.path.join(ROOT, "plugin", "hooks", "hooks.json")
COPILOT_HOOKS = os.path.join(ROOT, "plugin", "copilot-hooks.json")
COMMAND = 'python3 -I "${CLAUDE_PLUGIN_ROOT}/bin/record.py" --tool claude || true'
COPILOT_COMMAND = 'python3 -I "${PLUGIN_ROOT}/bin/record.py" --tool copilot || true'
EVENTS = ["SessionStart", "UserPromptSubmit", "PreToolUse", "SubagentStart",
          "SubagentStop", "Stop", "Notification", "SessionEnd"]


class RecordHookTests(unittest.TestCase):
    def setUp(self):
        self.xdg = tempfile.mkdtemp(prefix="teams-xdg-")
        self.addCleanup(shutil.rmtree, self.xdg, True)
        self.sdir = os.path.join(self.xdg, "herdr-teams")

    def run_record(self, stdin, xdg=None, args=()):
        env = dict(os.environ, XDG_STATE_HOME=xdg or self.xdg)
        return subprocess.run(["python3", "-I", RECORD, *args], input=stdin.encode(),
                              capture_output=True, env=env, timeout=30)

    def repo(self):
        repo = make_repo("repo_ok")
        self.addCleanup(shutil.rmtree, os.path.dirname(repo), True)
        return repo

    def test_writes_status(self):
        r = self.run_record(json.dumps(payload("01_session_start", self.repo())))
        self.assertEqual((r.returncode, r.stdout, r.stderr), (0, b"", b""))
        with open(os.path.join(self.sdir, "status.json"), encoding="utf-8") as f:
            self.assertEqual(json.load(f)["teams"][0]["session_id"], "s1")

    def test_no_team_no_state(self):
        d = tempfile.mkdtemp(prefix="teams-noteam-")
        self.addCleanup(shutil.rmtree, d, True)
        os.makedirs(os.path.join(d, ".git"))
        r = self.run_record(json.dumps(payload("01_session_start", d)))
        self.assertEqual((r.returncode, r.stdout, r.stderr), (0, b"", b""))
        self.assertEqual(os.listdir(self.xdg), [])

    def test_record_never_fails(self):
        ro = os.path.join(self.xdg, "ro")
        os.makedirs(ro)
        os.chmod(ro, stat.S_IRUSR | stat.S_IXUSR)
        self.addCleanup(os.chmod, ro, stat.S_IRWXU)
        good = json.dumps(payload("01_session_start", self.repo()))
        for stdin, xdg in (("not json", None), ("{}", None), ("[1, 2]", None),
                           ('{"cwd": 5, "session_id": []}', None), (good, ro)):
            r = self.run_record(stdin, xdg)
            self.assertEqual((r.returncode, r.stdout, r.stderr), (0, b"", b""), stdin[:20])

    def spawn_many(self, aids):
        repo = self.repo()
        env = dict(os.environ, XDG_STATE_HOME=self.xdg)
        procs = []
        for i, aid in enumerate(aids):
            ev = payload("05_pre_tool_bash_a1", repo, agent_id=aid, agent_type="ulla",
                         tool_input={"command": "step %d" % i})
            p = subprocess.Popen(["python3", "-I", RECORD], stdin=subprocess.PIPE,
                                 stdout=subprocess.PIPE, stderr=subprocess.PIPE, env=env)
            procs.append((p, json.dumps(ev).encode()))
        for p, data in procs:
            p.stdin.write(data)
            p.stdin.close()
        for p, _ in procs:
            self.assertEqual(p.wait(timeout=60), 0)
            self.assertEqual((p.stdout.read(), p.stderr.read()), (b"", b""))
            p.stdout.close()
            p.stderr.close()
        with open(os.path.join(self.sdir, "status.json"), encoding="utf-8") as f:
            json.load(f)
        with open(os.path.join(self.sdir, "sessions", "s1.json"), encoding="utf-8") as f:
            return json.load(f)

    def test_concurrent_records(self):
        s = self.spawn_many(["a%d" % (i % 2) for i in range(20)])
        self.assertEqual(set(s["runs"]), {"a0", "a1"})

    def test_concurrent_records_no_lost_updates(self):
        aids = ["a%d" % i for i in range(20)]
        self.assertEqual(set(self.spawn_many(aids)["runs"]), set(aids))

    def test_hooks_json(self):
        with open(HOOKS, encoding="utf-8") as f:
            data = json.load(f)
        self.assertEqual(sorted(data["hooks"]), sorted(EVENTS))
        for event, groups in data["hooks"].items():
            self.assertEqual(len(groups), 1, event)
            self.assertNotIn("matcher", groups[0], event)
            self.assertEqual(groups[0]["hooks"], [{"type": "command", "command": COMMAND,
                                                    "async": True, "timeout": 10}], event)

    def test_lock_timeout_gives_up(self):
        os.makedirs(self.sdir)
        with open(os.path.join(self.sdir, "lock"), "a") as f:
            fcntl.flock(f, fcntl.LOCK_EX)
            t0 = time.monotonic()
            r = self.run_record(json.dumps(payload("01_session_start", self.repo())))
            elapsed = time.monotonic() - t0
            fcntl.flock(f, fcntl.LOCK_UN)
        self.assertEqual((r.returncode, r.stdout, r.stderr), (0, b"", b""))
        self.assertLess(elapsed, 3.0)
        self.assertGreaterEqual(elapsed, 1.9)
        self.assertEqual(sorted(os.listdir(self.sdir)), ["lock"])

    def test_lock_released_late_records_in_one_wait(self):
        import threading
        os.makedirs(self.sdir)
        repo = self.repo()
        f = open(os.path.join(self.sdir, "lock"), "a")
        fcntl.flock(f, fcntl.LOCK_EX)

        def release():
            fcntl.flock(f, fcntl.LOCK_UN)
            f.close()
        timer = threading.Timer(1.5, release)
        timer.start()
        self.addCleanup(timer.cancel)
        t0 = time.monotonic()
        r = self.run_record(json.dumps(payload("01_session_start", repo)))
        elapsed = time.monotonic() - t0
        timer.join()
        self.assertEqual((r.returncode, r.stdout, r.stderr), (0, b"", b""))
        self.assertLess(elapsed, 3.5)
        self.assertGreaterEqual(elapsed, 1.4)
        self.assertTrue(os.path.exists(os.path.join(self.sdir, "sessions", "s1.json")))
        with open(os.path.join(self.sdir, "status.json"), encoding="utf-8") as fh:
            self.assertEqual(json.load(fh)["teams"][0]["session_id"], "s1")

    def test_tool_copilot_flag(self):
        repo = self.repo()
        ev = payload("01_session_start", repo)
        r = self.run_record(json.dumps(ev), args=("--tool", "copilot"))
        self.assertEqual((r.returncode, r.stdout, r.stderr), (0, b"", b""))
        with open(os.path.join(self.sdir, "status.json"), encoding="utf-8") as f:
            self.assertEqual(json.load(f)["teams"][0]["tool"], "copilot")

    def test_copilot_hooks_json(self):
        with open(COPILOT_HOOKS, encoding="utf-8") as f:
            data = json.load(f)
        self.assertEqual(data["version"], 1)
        self.assertEqual(sorted(data["hooks"]), sorted(EVENTS))
        for event, entries in data["hooks"].items():
            self.assertEqual(entries, [{"type": "command", "bash": COPILOT_COMMAND,
                                        "timeoutSec": 5}], event)
            self.assertNotIn("async", entries[0], event)

    def test_every_hook_command_ends_with_or_true(self):
        with open(HOOKS, encoding="utf-8") as f:
            claude = [h["command"] for groups in json.load(f)["hooks"].values()
                      for g in groups for h in g["hooks"]]
        with open(COPILOT_HOOKS, encoding="utf-8") as f:
            copilot = [h["bash"] for entries in json.load(f)["hooks"].values() for h in entries]
        self.assertEqual(len(claude), len(EVENTS))
        self.assertEqual(len(copilot), len(EVENTS))
        for cmd in claude + copilot:
            self.assertTrue(cmd.endswith(" || true"), cmd)

    def test_copilot_command_exits_zero_without_plugin_root(self):
        with open(COPILOT_HOOKS, encoding="utf-8") as f:
            cmd = json.load(f)["hooks"]["PreToolUse"][0]["bash"]
        env = {k: v for k, v in os.environ.items() if k != "PLUGIN_ROOT"}
        env["XDG_STATE_HOME"] = self.xdg
        r = subprocess.run(["sh", "-c", cmd], input=b"{}", env=env, capture_output=True,
                           timeout=10)
        self.assertEqual(r.returncode, 0)


if __name__ == "__main__":
    unittest.main()
