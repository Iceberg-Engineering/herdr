import json
import os
import subprocess
import sys
import tempfile
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
HELPER = os.path.join(ROOT, "strip", "mod", "helper.py")


def asst(*blocks, ts="2026-12-12T10:00:00.000Z"):
    return {"type": "assistant", "timestamp": ts, "message": {"role": "assistant", "content": list(blocks)}}


def user(content, ts="2026-12-12T10:00:05.000Z"):
    return {"type": "user", "timestamp": ts, "message": {"role": "user", "content": content}}


def tool(name, **inp):
    return {"type": "tool_use", "id": "t1", "name": name, "input": inp}


class FeedTests(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.TemporaryDirectory()
        self.addCleanup(self.dir.cleanup)

    def write(self, objs, name="t.jsonl"):
        p = os.path.join(self.dir.name, name)
        with open(p, "w") as f:
            for o in objs:
                f.write(json.dumps(o) + "\n")
        return p

    def feed(self, path, *extra):
        r = subprocess.run([sys.executable, "-I", HELPER, "feed", path, *extra],
                           capture_output=True, text=True)
        self.assertEqual(r.returncode, 0, r.stderr)
        return json.loads(r.stdout)

    def test_feed_kinds(self):
        p = self.write([
            user("SECRET USER PROMPT"),
            asst({"type": "thinking", "thinking": "SECRET THOUGHT"}),
            asst(tool("Read", file_path="/a/b/c.py")),
            asst(tool("Edit", file_path="/a/b/d.py", old_string="x", new_string="y")),
            asst(tool("Bash", command="pytest -q\nsecond line")),
            user([{"type": "tool_result", "tool_use_id": "t1", "content": "3 passed\nin 1s"}]),
            user([{"type": "text", "text": "SECRET TYPED"}]),
            asst({"type": "text", "text": "All done " + "x" * 400}),
        ])
        out = self.feed(p)
        self.assertEqual([e["kind"] for e in out], ["read", "edit", "run", "output", "say"])
        self.assertIn("c.py", out[0]["text"])
        self.assertIn("pytest -q", out[2]["text"])
        self.assertNotIn("second", out[2]["text"])
        self.assertIn("3 passed", out[3]["text"])
        for e in out:
            self.assertLessEqual(len(e["text"]), 200)
            self.assertEqual(set(e), {"t", "kind", "text"})
        self.assertIsInstance(out[0]["t"], int)
        blob = json.dumps(out)
        for s in ("SECRET",):
            self.assertNotIn(s, blob)

    def test_feed_lines_limit(self):
        p = self.write([asst(tool("Read", file_path=f"/f{i}")) for i in range(10)])
        out = self.feed(p, "--lines", "3")
        self.assertEqual([e["text"][-2:] for e in out], ["f7", "f8", "f9"])

    def test_feed_tail_only(self):
        objs = [asst(tool("Read", file_path=f"/old{i}.py")) for i in range(5)]
        objs.append({"type": "pad", "x": "p" * (3 * 1024 * 1024)})
        objs.append(asst(tool("Read", file_path="/last.py")))
        p = self.write(objs)
        self.assertGreater(os.path.getsize(p), 3 * 1024 * 1024)
        out = self.feed(p)
        self.assertEqual([e["text"] for e in out], ["Read /last.py"])

    def test_feed_without_transcript(self):
        self.assertEqual(self.feed(os.path.join(self.dir.name, "nope.jsonl")), [])
        self.assertEqual(self.feed(self.dir.name), [])
        wrong = self.write([asst(tool("Read", file_path="/a"))], name="t.txt")
        self.assertEqual(self.feed(wrong), [])
        self.assertEqual(self.feed(""), [])

    def test_garbage_lines_skipped(self):
        p = os.path.join(self.dir.name, "g.jsonl")
        with open(p, "w") as f:
            f.write("not json\n[1]\n" + json.dumps(asst(tool("Bash", command="ls"))) + "\n{\"type\":")
        self.assertEqual([e["kind"] for e in self.feed(p)], ["run"])


if __name__ == "__main__":
    unittest.main()
