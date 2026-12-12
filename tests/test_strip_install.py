import hashlib
import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
INSTALL = os.path.join(ROOT, "strip", "install.py")
FIXTURE = os.path.join(ROOT, "strip", "fixtures", "main-0.1.21.json")
MOD = os.path.join(ROOT, "strip", "mod")


def run(*args):
    return subprocess.run([sys.executable, INSTALL, *args], capture_output=True, text=True)


def sha(path):
    with open(path, "rb") as f:
        return hashlib.sha256(f.read()).hexdigest()


def find(node, nid):
    if node.get("id") == nid:
        return node
    for c in node.get("children", []):
        r = find(c, nid)
        if r:
            return r
    return None


class InstallTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp(prefix="strip-test-")
        self.addCleanup(shutil.rmtree, self.tmp, True)
        self.herdr = os.path.join(self.tmp, "herdr-app")
        os.makedirs(os.path.join(self.herdr, "layouts"))
        self.main = os.path.join(self.herdr, "layouts", "main.json")
        shutil.copy(FIXTURE, self.main)
        self.team = os.path.join(self.herdr, "layouts", "team.json")

    def snapshot(self):
        out = {}
        for d, _, fs in os.walk(self.herdr):
            for f in fs:
                p = os.path.join(d, f)
                out[p] = sha(p)
        return out

    def test_install_writes_mod_and_layout(self):
        before = sha(self.main)
        r = run("--herdr", self.herdr)
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertEqual(sha(self.main), before)
        for name in os.listdir(MOD):
            if not name.endswith((".js", ".json", ".py", ".svg", ".png")):
                continue
            if name == "jsconfig.json":
                self.assertFalse(os.path.exists(os.path.join(self.herdr, "mods", "team", name)))
                continue
            self.assertTrue(os.path.exists(os.path.join(self.herdr, "mods", "team", name)))
        with open(os.path.join(self.herdr, "mods", "team", "mod.json")) as f:
            self.assertEqual(json.load(f), {"place": "none", "title": "Team"})
        with open(self.team) as f:
            team = json.load(f)
        with open(self.main) as f:
            main = json.load(f)
        self.assertNotIn("installed_by", team)
        with open(os.path.join(self.herdr, "mods", "team", "install.json")) as f:
            inst = json.load(f)
        self.assertEqual(inst["installed_by"], "herdr-teams")
        self.assertEqual(inst["layout"], "team")
        self.assertEqual(inst["files"], sorted(n for n in os.listdir(MOD)
                                               if n != "jsconfig.json" and n.endswith((".js", ".json", ".py", ".svg", ".png"))))
        self.assertEqual(team["cloned_from"]["name"], "main")
        kids = [c["id"] for c in find(team, "work")["children"]]
        i = kids.index("tabs")
        self.assertEqual(kids[i + 1], "team")
        block = find(team, "work")["children"][i + 1]
        self.assertEqual(block, {"id": "team", "type": "block", "size": {"px": 104},
                                 "min": 60, "max": 420, "content": {"mod": "team"}})
        # otherwise identical to main
        team.pop("cloned_from")
        find(team, "work")["children"].pop(i + 1)
        main.pop("cloned_from", None)
        self.assertEqual(team, main)

    def test_reinstall_over_own_layout(self):
        self.assertEqual(run("--herdr", self.herdr).returncode, 0)
        self.assertEqual(run("--herdr", self.herdr).returncode, 0)

    def test_refuses_foreign_team_layout(self):
        with open(self.team, "w") as f:
            f.write('{"id": "root", "type": "row"}')
        before = self.snapshot()
        r = run("--herdr", self.herdr)
        self.assertEqual(r.returncode, 1)
        self.assertTrue(r.stderr or r.stdout)
        self.assertEqual(self.snapshot(), before)

    def test_refuses_marker_present_but_block_missing(self):
        self.assertEqual(run("--herdr", self.herdr).returncode, 0)
        with open(self.main) as f:
            plain = f.read()
        with open(self.team, "w") as f:
            f.write(plain)
        before = self.snapshot()
        r = run("--herdr", self.herdr)
        self.assertEqual(r.returncode, 1)
        self.assertEqual(self.snapshot(), before)

    def test_tilde_path_expanded(self):
        home = os.path.join(self.tmp, "home")
        os.makedirs(os.path.join(home, ".cfg", "layouts"))
        shutil.copy(FIXTURE, os.path.join(home, ".cfg", "layouts", "main.json"))
        env = dict(os.environ, HOME=home)
        r = subprocess.run([sys.executable, INSTALL, "--herdr", "~/.cfg"],
                           capture_output=True, text=True, env=env)
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertTrue(os.path.exists(os.path.join(home, ".cfg", "layouts", "team.json")))
        self.assertFalse(os.path.exists("~"))

    def test_refuses_symlinked_layout(self):
        other = os.path.join(self.tmp, "other.json")
        with open(other, "w") as f:
            f.write("{}")
        os.symlink(other, self.team)
        r = run("--herdr", self.herdr)
        self.assertEqual(r.returncode, 1)
        with open(other) as f:
            self.assertEqual(f.read(), "{}")
        self.assertFalse(os.path.exists(os.path.join(self.herdr, "mods")))

    def test_refuses_symlinked_mod_dir(self):
        other = os.path.join(self.tmp, "elsewhere")
        os.makedirs(other)
        os.makedirs(os.path.join(self.herdr, "mods"))
        os.symlink(other, os.path.join(self.herdr, "mods", "team"))
        r = run("--herdr", self.herdr)
        self.assertEqual(r.returncode, 1)
        self.assertEqual(os.listdir(other), [])
        self.assertFalse(os.path.exists(self.team))

    def test_stale_files_removed_foreign_kept(self):
        self.assertEqual(run("--herdr", self.herdr).returncode, 0)
        d = os.path.join(self.herdr, "mods", "team")
        for n in ("old.js", "gpui-kit.d.ts", "jsconfig.json"):
            with open(os.path.join(d, n), "w") as f:
                f.write("x")
        ip = os.path.join(d, "install.json")
        with open(ip) as f:
            inst = json.load(f)
        inst["files"].append("old.js")
        with open(ip, "w") as f:
            json.dump(inst, f)
        self.assertEqual(run("--herdr", self.herdr).returncode, 0)
        self.assertFalse(os.path.exists(os.path.join(d, "old.js")))
        self.assertTrue(os.path.exists(os.path.join(d, "gpui-kit.d.ts")))
        self.assertTrue(os.path.exists(os.path.join(d, "jsconfig.json")))
        with open(ip) as f:
            self.assertNotIn("old.js", json.load(f)["files"])

    def test_missing_version_leaves_cloned_from_out(self):
        empty = os.path.join(self.tmp, "emptybin")
        os.makedirs(empty)
        r = subprocess.run([sys.executable, INSTALL, "--herdr", self.herdr],
                           capture_output=True, text=True, env=dict(os.environ, PATH=empty))
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertIn("warning", r.stderr)
        with open(self.team) as f:
            team = json.load(f)
        self.assertNotIn("cloned_from", team)
        self.assertNotIn("unknown", json.dumps(team["cloned_from"]) if "cloned_from" in team else "")

    def test_refuses_unknown_main_structure(self):
        with open(self.main, "w") as f:
            json.dump({"id": "root", "type": "row", "children": []}, f)
        before = self.snapshot()
        r = run("--herdr", self.herdr)
        self.assertEqual(r.returncode, 1)
        self.assertEqual(self.snapshot(), before)
        self.assertFalse(os.path.exists(self.team))

    def test_copies_only_mod_source_files(self):
        junk = [os.path.join(MOD, "__pycache__"), os.path.join(MOD, ".hidden.js"),
                os.path.join(MOD, "notes.txt"), os.path.join(MOD, "sub.js")]
        self.addCleanup(shutil.rmtree, junk[0], True)
        os.makedirs(junk[0])
        with open(os.path.join(junk[0], "helper.cpython-311.pyc"), "w") as f:
            f.write("x")
        os.makedirs(junk[3])  # a directory with a source-like name
        self.addCleanup(shutil.rmtree, junk[3], True)
        for p in junk[1:3]:
            with open(p, "w") as f:
                f.write("x")
            self.addCleanup(os.remove, p)
        r = run("--herdr", self.herdr)
        self.assertEqual(r.returncode, 0, r.stderr)
        dst = os.path.join(self.herdr, "mods", "team")
        got = set(os.listdir(dst))
        for bad in ("__pycache__", ".hidden.js", "notes.txt", "sub.js"):
            self.assertNotIn(bad, got)
        self.assertIn("main.js", got)
        with open(os.path.join(dst, "install.json")) as f:
            self.assertNotIn("__pycache__", json.load(f)["files"])

    def test_dry_run_writes_nothing(self):
        before = self.snapshot()
        r = run("--herdr", self.herdr, "--dry-run")
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertEqual(self.snapshot(), before)
        self.assertFalse(os.path.exists(os.path.join(self.herdr, "mods")))
        self.assertTrue(r.stdout.strip())


class ModTests(unittest.TestCase):
    def test_model_has_no_herdr_imports(self):
        with open(os.path.join(MOD, "model.js")) as f:
            src = f.read()
        self.assertNotIn("gpui-kit", src)
        self.assertNotIn("gpui-base", src)
        self.assertNotRegex(src, r"""from\s+["']herdr["']""")

    @unittest.skipUnless(shutil.which("herdr-app"), "herdr-app not on PATH")
    def test_herdr_check_passes(self):
        tmp = tempfile.mkdtemp(prefix="strip-check-")
        self.addCleanup(shutil.rmtree, tmp, True)
        dst = os.path.join(tmp, "team")
        shutil.copytree(MOD, dst)
        r = subprocess.run(["herdr-app", "check", dst], capture_output=True, text=True)
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)


if __name__ == "__main__":
    unittest.main()
