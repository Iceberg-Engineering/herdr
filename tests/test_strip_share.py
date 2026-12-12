"""Task 7: shared status through hidden refs (helper.py share).

Every test uses a local bare repo as origin, two clones (Linus and Kristofer),
a temp state dir per person and a stub `gh` on PATH. No network, no real remote.
"""
import json
import os
import shutil
import stat
import subprocess
import sys
import tempfile
import time
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
HELPER = os.path.join(ROOT, "strip", "mod", "helper.py")
GIT = shutil.which("git")

TEAM_KEYS = {"project", "feature", "phase", "parts", "checks", "needs_you", "finish", "tokens",
             "started", "last_event", "started_by", "members"}
MEMBER_KEYS = {"id", "name", "role", "status", "task", "started", "tokens"}

TOML = """base_version = "0.1.0"
project = "disc"
finish = "pr"
share_status = %s
repos = ["."]
plans_dir = "docs/plans"
"""


IDENT = {"GIT_AUTHOR_NAME": "t", "GIT_AUTHOR_EMAIL": "t@t", "GIT_COMMITTER_NAME": "t",
         "GIT_COMMITTER_EMAIL": "t@t"}


def git(*args, cwd=None, check=True, input_text=None, env=None):
    r = subprocess.run([GIT, *args], cwd=cwd, capture_output=True, text=True, input=input_text,
                       env={**os.environ, "GIT_CONFIG_NOSYSTEM": "1", **(env or {})})
    if check and r.returncode != 0:
        raise AssertionError(f"git {args}: {r.stderr}")
    return r.stdout.strip()


def team(repo, now, **kw):
    t = {
        "tool": "claude", "session_id": "sess-SECRET", "project": "disc", "repo": repo,
        "kind": "team", "started_by": "linus", "started": now - 60000, "last_event": now,
        "ended": None, "branch": "feat/SECRET-branch", "feature": "Putter search",
        "phase": "building", "plan": "docs/plans/SECRET-plan.md",
        "parts": {"total": 3, "done": 1}, "checks": {"tests": "passed"},
        "needs_you": None, "finish": "pr", "tokens": 1234,
        "members": [{"id": "dev", "name": "Dev", "role": "builder", "model": "sonnet",
                     "runner": "host", "status": "working", "task": "Write search",
                     "step": "Bash SECRET-step", "started": now - 30000, "ended": None,
                     "tokens": 500, "transcript": "/home/SECRET/t.jsonl"}],
    }
    t.update(kw)
    return t


@unittest.skipUnless(GIT, "git not on PATH")
class ShareTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp(prefix="strip-share-")
        self.addCleanup(self._cleanup)
        self.home = os.path.join(self.tmp, "home")
        os.makedirs(self.home)
        self.origin = os.path.join(self.tmp, "origin.git")
        git("init", "-q", "--bare", self.origin)
        self.people = {}
        for login in ("linus", "kris"):
            self.add_person(login)

    def _cleanup(self):
        for root, dirs, _files in os.walk(self.tmp):
            for d in dirs:
                try:
                    os.chmod(os.path.join(root, d), 0o755)
                except OSError:
                    pass
        shutil.rmtree(self.tmp, True)

    def add_person(self, login, share="true", gh=True):
        clone = os.path.join(self.tmp, login, "disc_golf_sw")
        os.makedirs(os.path.dirname(clone))
        git("clone", "-q", self.origin, clone)
        os.makedirs(os.path.join(clone, "team"))
        with open(os.path.join(clone, "team", "team.toml"), "w") as f:
            f.write(TOML % share)
        state = os.path.join(self.tmp, login, "state")
        os.makedirs(state)
        bindir = os.path.join(self.tmp, login, "bin")
        os.makedirs(bindir)
        pushlog = os.path.join(self.tmp, login, "pushes.log")
        ghlog = os.path.join(self.tmp, login, "gh.log")
        with open(os.path.join(bindir, "git"), "w") as f:
            f.write('#!/bin/sh\nfor a in "$@"; do [ "$a" = push ] && echo push >> "%s"; done\n'
                    'exec "%s" "$@"\n' % (pushlog, GIT))
        with open(os.path.join(bindir, "gh"), "w") as f:
            if gh:
                f.write('#!/bin/sh\necho "$@" >> "%s"\n[ "$1 $2" = "api user" ] && echo %s && exit 0\nexit 1\n'
                        % (ghlog, login))
            else:
                f.write("#!/bin/sh\nexit 1\n")
        for n in ("git", "gh"):
            os.chmod(os.path.join(bindir, n), 0o755)
        self.people[login] = {"clone": clone, "state": state, "bin": bindir,
                              "pushlog": pushlog, "ghlog": ghlog}
        self.write_status(login)
        return self.people[login]

    def write_status(self, login, *teams):
        p = self.people[login]
        now = int(time.time() * 1000)
        if not teams:
            teams = (team(p["clone"], now),)
        with open(os.path.join(p["state"], "status.json"), "w") as f:
            json.dump({"version": 1, "generated": now, "user": login,
                       "teams": list(teams), "history": [{"feature": "SECRET-history"}]}, f)

    def share(self, login):
        p = self.people[login]
        env = {"PATH": p["bin"] + os.pathsep + os.environ.get("PATH", ""), "HOME": self.home,
               "GIT_CONFIG_NOSYSTEM": "1", "LANG": "C.UTF-8"}
        t0 = time.monotonic()
        r = subprocess.run([sys.executable, "-I", HELPER, "share", "--state", p["state"]],
                           capture_output=True, text=True, env=env, timeout=60,
                           stdin=subprocess.DEVNULL)
        self.elapsed = time.monotonic() - t0
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertEqual(r.stdout, "")
        return r

    def pushes(self, login):
        try:
            with open(self.people[login]["pushlog"]) as f:
                return len(f.read().split())
        except FileNotFoundError:
            return 0

    def error(self, login):
        try:
            with open(os.path.join(self.people[login]["state"], "share-error.txt")) as f:
                return f.read()
        except FileNotFoundError:
            return ""

    def ref(self, login):
        return git("--git-dir", self.origin, "for-each-ref", "--format=%(objectname)",
                   f"refs/team-status/{login}")

    def shared(self, login):
        return json.loads(git("--git-dir", self.origin, "show", f"refs/team-status/{login}:status.json"))

    def remote_file(self, login, name):
        path = os.path.join(self.people[login]["state"], "remote", name)
        with open(path) as f:
            return json.load(f)

    # ---- tests ---------------------------------------------------------

    def test_share_pushes_only_allowed_fields(self):
        clone = self.people["linus"]["clone"]
        heads = git("for-each-ref", "refs/heads", cwd=clone)
        head = git("symbolic-ref", "HEAD", cwd=clone)
        self.share("linus")
        self.assertEqual(self.error("linus").strip(), "")
        self.assertTrue(self.ref("linus"))
        data = self.shared("linus")
        self.assertEqual(len(data["teams"]), 1)
        t = data["teams"][0]
        self.assertLessEqual(set(t), TEAM_KEYS)
        self.assertEqual(t["feature"], "Putter search")
        self.assertEqual(t["parts"], {"total": 3, "done": 1})
        for m in t["members"]:
            self.assertLessEqual(set(m), MEMBER_KEYS)
        self.assertEqual(t["members"][0]["task"], "Write search")
        self.assertIsInstance(data["generated"], int)
        self.assertEqual(data.get("history", []), [])
        blob = json.dumps(data)
        self.assertNotIn("SECRET", blob)
        self.assertNotIn(self.tmp, blob)
        # The commit has only status.json; working tree, HEAD and branches untouched.
        files = git("--git-dir", self.origin, "ls-tree", "--name-only", "refs/team-status/linus")
        self.assertEqual(files, "status.json")
        self.assertEqual(git("for-each-ref", "refs/heads", cwd=clone), heads)
        self.assertEqual(git("symbolic-ref", "HEAD", cwd=clone), head)
        self.assertEqual(git("status", "--porcelain", cwd=clone), "?? team/")

    def test_share_scrubs_paths_and_secrets(self):
        p = self.people["linus"]
        now = int(time.time() * 1000)
        tok = "ghp_" + "A1b2C3d4E5" * 4
        q = f"Read /home/SECRET/dir/notes.txt and ~/SECRET/x.md with {tok}, ok?"
        member = dict(team(p["clone"], now)["members"][0], task=f"fix the putt/drive split in ./SECRET/a.py key={tok}")
        self.write_status("linus", team(
            p["clone"], now, feature="Use https://user:SECRET-pw@example.com/x then ../SECRET/y.js",
            needs_you={"member": "dev", "question": q}, members=[member],
            checks={"lint " + "deadbeef" * 5: "failed"}))
        self.share("linus")
        t = self.shared("linus")["teams"][0]
        blob = json.dumps(t)
        self.assertNotIn("SECRET", blob)
        self.assertNotIn(tok, blob)
        self.assertNotIn("deadbeef" * 5, blob)
        self.assertIn("notes.txt", t["needs_you"]["question"])
        self.assertIn("x.md", t["needs_you"]["question"])
        self.assertIn("[redacted]", t["needs_you"]["question"])
        self.assertIn("fix the putt/drive split", t["members"][0]["task"])
        self.assertIn("a.py", t["members"][0]["task"])
        self.assertIn("[redacted]", t["members"][0]["task"])
        self.assertIn("https://example.com/x", t["feature"])
        # Remote files are scrubbed too, even if the other side did not.
        raw = {"version": 1, "generated": now, "history": [], "teams": [
            {"project": "disc", "feature": "see /home/SECRET/f.txt", "members": [
                {"id": "a", "name": "A", "status": "working", "task": "use " + tok}]}]}
        k = self.people["kris"]["clone"]
        blob_sha = git("hash-object", "-w", "--stdin", cwd=k, input_text=json.dumps(raw))
        tree = git("mktree", cwd=k, input_text=f"100644 blob {blob_sha}\tstatus.json\n")
        commit = git("commit-tree", tree, "-m", "x", cwd=k, env=IDENT)
        git("push", "-q", "origin", f"{commit}:refs/team-status/evil", cwd=k)
        self.share("linus")
        got = json.dumps(self.remote_file("linus", "disc--evil.json"))
        self.assertNotIn("SECRET", got)
        self.assertNotIn(tok, got)
        self.assertIn("f.txt", got)

    def test_share_fetch_leaves_no_fetch_head(self):
        self.share("linus")
        self.share("kris")
        self.assertFalse(os.path.exists(os.path.join(self.people["kris"]["clone"], ".git", "FETCH_HEAD")))

    def test_share_deletes_ref_once_after_opt_out(self):
        self.share("linus")
        self.assertTrue(self.ref("linus"))
        with open(os.path.join(self.people["linus"]["clone"], "team", "team.toml"), "w") as f:
            f.write(TOML % "false")
        self.share("linus")
        self.assertEqual(self.ref("linus"), "")
        self.assertEqual(self.pushes("linus"), 2)
        self.share("linus")
        self.assertEqual(self.pushes("linus"), 2)  # not repeated

    def test_share_deletes_ref_when_team_ends(self):
        p = self.people["linus"]
        self.share("linus")
        now = int(time.time() * 1000)
        self.write_status("linus", team(p["clone"], now, ended=now))
        self.share("linus")
        self.assertEqual(self.ref("linus"), "")

    def test_share_login_change_deletes_old_ref(self):
        p = self.people["linus"]
        self.share("linus")
        with open(os.path.join(p["state"], "login"), "w") as f:
            f.write("linus2\n")
        self.share("linus")
        self.assertEqual(self.ref("linus"), "")
        self.assertTrue(self.ref("linus2"))

    def test_share_never_walks_up_to_parent_repo(self):
        p = self.people["linus"]
        with open(os.path.join(p["clone"], "team", "team.toml"), "w") as f:
            f.write((TOML % "true").replace('repos = ["."]', 'repos = ["team"]'))
        self.share("linus")
        self.assertEqual(git("--git-dir", self.origin, "for-each-ref", "refs/team-status"), "")
        self.assertTrue(self.error("linus").strip())

    def test_share_drops_tampered_retire_login(self):
        p = self.people["linus"]
        self.share("linus")
        path = os.path.join(p["state"], "share-state.json")
        with open(path) as f:
            st = json.load(f)
        for v in st["pushed"].values():
            v["retire"] = ["x/../../heads/main"]
        with open(path, "w") as f:
            json.dump(st, f)
        self.share("linus")
        self.assertEqual(self.pushes("linus"), 1)  # no delete push
        with open(path) as f:
            st = json.load(f)
        for v in st["pushed"].values():
            self.assertEqual(v.get("retire", []), [])

    def test_share_rejects_bad_logins(self):
        for bad in ("a..b", "linus.lock"):
            p = self.people["linus"]
            with open(os.path.join(p["bin"], "gh"), "w") as f:
                f.write("#!/bin/sh\necho %s\n" % bad)
            self.share("linus")
            self.assertEqual(git("--git-dir", self.origin, "for-each-ref", "refs/team-status"), "")
            self.assertTrue(self.error("linus").strip())

    def test_share_skips_teams_without_opt_in(self):
        for value in ("false", '"true"'):
            with open(os.path.join(self.people["linus"]["clone"], "team", "team.toml"), "w") as f:
                f.write(TOML % value)
            self.share("linus")
            self.assertEqual(self.ref("linus"), "")
            self.assertEqual(self.pushes("linus"), 0)
            self.assertEqual(self.error("linus").strip(), "")

    def test_share_skips_ended_team(self):
        p = self.people["linus"]
        now = int(time.time() * 1000)
        self.write_status("linus", team(p["clone"], now, ended=now))
        self.share("linus")
        self.assertEqual(self.ref("linus"), "")

    def test_share_fetch_writes_remote(self):
        self.share("linus")
        self.share("kris")
        got = self.remote_file("kris", "disc--linus.json")
        self.assertEqual(got["login"], "linus")
        st = got["status"]
        self.assertIsInstance(st["generated"], int)
        self.assertEqual(st["teams"][0]["feature"], "Putter search")
        self.assertEqual(st["teams"][0]["project"], "disc")
        self.assertEqual(st["history"], [])
        names = os.listdir(os.path.join(self.people["kris"]["state"], "remote"))
        self.assertEqual(names, ["disc--linus.json"])  # never its own login
        self.share("linus")
        self.assertEqual(self.remote_file("linus", "disc--kris.json")["login"], "kris")
        # A login gone from the remote: its file goes too.
        git("--git-dir", self.origin, "update-ref", "-d", "refs/team-status/linus")
        self.share("kris")
        self.assertEqual(os.listdir(os.path.join(self.people["kris"]["state"], "remote")), [])

    def test_share_fetch_without_local_team(self):
        self.share("linus")
        self.share("kris")
        # Kristofer's team ends; his strip keeps fetching the repo it shared in.
        with open(os.path.join(self.people["kris"]["state"], "status.json"), "w") as f:
            json.dump({"version": 1, "generated": 0, "teams": [], "history": []}, f)
        git("--git-dir", self.origin, "update-ref", "-d", "refs/team-status/linus")
        self.share("kris")
        self.assertEqual(os.listdir(os.path.join(self.people["kris"]["state"], "remote")), [])

    def test_share_rate_limit(self):
        self.share("linus")
        self.share("linus")
        self.assertEqual(self.pushes("linus"), 1)

    def test_share_pushes_change_after_gap(self):
        p = self.people["linus"]
        self.share("linus")
        path = os.path.join(p["state"], "share-state.json")
        with open(path) as f:
            st = json.load(f)
        for v in st["pushed"].values():
            v["t"] -= 31000
        with open(path, "w") as f:
            json.dump(st, f)
        now = int(time.time() * 1000)
        self.write_status("linus", team(p["clone"], now, tokens=9999))
        self.share("linus")
        self.assertEqual(self.pushes("linus"), 2)
        self.assertEqual(self.shared("linus")["teams"][0]["tokens"], 9999)

    def test_share_needs_you_pushes_at_once(self):
        p = self.people["linus"]
        self.share("linus")
        now = int(time.time() * 1000)
        self.write_status("linus", team(p["clone"], now, needs_you={"member": "dev", "question": "Ship it?"}))
        self.share("linus")
        self.assertEqual(self.pushes("linus"), 2)
        self.assertEqual(self.shared("linus")["teams"][0]["needs_you"],
                         {"member": "dev", "question": "Ship it?"})

    def test_ref_is_single_commit(self):
        p = self.people["linus"]
        for i in range(3):
            now = int(time.time() * 1000)
            self.write_status("linus", team(p["clone"], now, needs_you={"member": "dev", "question": f"q{i}"}))
            self.share("linus")
        self.assertEqual(self.pushes("linus"), 3)
        self.assertEqual(git("--git-dir", self.origin, "rev-list", "--count", "refs/team-status/linus"), "1")
        self.assertEqual(git("--git-dir", self.origin, "log", "-1", "--format=%P", "refs/team-status/linus"), "")
        self.assertEqual(self.shared("linus")["teams"][0]["needs_you"]["question"], "q2")

    def test_share_offline(self):
        os.rename(self.origin, self.origin + ".gone")
        self.share("linus")
        self.assertLess(self.elapsed, 20)
        err = self.error("linus")
        self.assertTrue(err.strip())
        self.assertNotIn("\n", err.strip())

    @unittest.skipIf(hasattr(os, "geteuid") and os.geteuid() == 0, "root ignores permissions")
    def test_share_no_rights(self):
        for root, dirs, files in os.walk(self.origin):
            for n in dirs + files:
                path = os.path.join(root, n)
                os.chmod(path, os.stat(path).st_mode & ~(stat.S_IWUSR | stat.S_IWGRP | stat.S_IWOTH))
        os.chmod(self.origin, 0o555)
        self.share("linus")
        self.assertLess(self.elapsed, 20)
        err = self.error("linus")
        self.assertTrue(err.strip())
        self.assertNotIn("\n", err.strip())

    def test_error_cleared_after_clean_run(self):
        os.rename(self.origin, self.origin + ".gone")
        self.share("linus")
        self.assertTrue(self.error("linus").strip())
        os.rename(self.origin + ".gone", self.origin)
        self.share("linus")
        self.assertEqual(self.error("linus").strip(), "")

    def test_login_cached(self):
        self.share("linus")
        self.share("linus")
        with open(self.people["linus"]["ghlog"]) as f:
            self.assertEqual(len(f.read().splitlines()), 1)
        with open(os.path.join(self.people["linus"]["state"], "login")) as f:
            self.assertEqual(f.read().strip(), "linus")

    def test_login_from_email_without_gh(self):
        p = self.add_person("kristofer", gh=False)
        git("config", "user.email", "kristofer.x@example.com", cwd=p["clone"])
        self.share("kristofer")
        self.assertTrue(self.ref("kristofer.x"))

    def test_email_login_cached(self):
        p = self.add_person("kristofer", gh=False)
        git("config", "user.email", "kristofer.x@example.com", cwd=p["clone"])
        self.share("kristofer")
        with open(os.path.join(p["state"], "login")) as f:
            self.assertEqual(f.read().strip(), "kristofer.x")

    def test_no_login_writes_error(self):
        self.add_person("anon", gh=False)
        self.share("anon")
        self.assertTrue(self.error("anon").strip())
        self.assertEqual(git("--git-dir", self.origin, "for-each-ref", "refs/team-status"), "")


if __name__ == "__main__":
    unittest.main()
