import json
import os
import shutil
import tempfile
import unittest

from teams.tokens import MAX_READ, Cursor, count_tokens
from tests.helpers import FIXTURES


def line(mid, i, c, o):
    return json.dumps({"type": "assistant", "message": {"id": mid, "usage": {
        "input_tokens": i, "cache_creation_input_tokens": c,
        "cache_read_input_tokens": 500, "output_tokens": o}}})


class TokenTests(unittest.TestCase):
    def setUp(self):
        d = tempfile.mkdtemp(prefix="teams-test-")
        self.addCleanup(shutil.rmtree, d, True)
        self.path = os.path.join(d, "t.jsonl")

    def basic(self):
        shutil.copy(os.path.join(FIXTURES, "transcripts", "basic.jsonl"), self.path)

    def test_counts_once_per_message(self):
        self.basic()
        n, cur = count_tokens(self.path, Cursor())
        self.assertEqual(n, 38)
        self.assertEqual(cur.last_id, "msg_2")

    def test_repeated_message_id(self):
        self.basic()
        _, cur = count_tokens(self.path, Cursor())
        with open(self.path, "a") as f:
            f.write(line("msg_2", 1, 0, 2) + "\n")
        n, cur = count_tokens(self.path, cur)
        self.assertEqual(n, 0)

    def test_partial_line(self):
        self.basic()
        _, cur = count_tokens(self.path, Cursor())
        full = line("msg_3", 3, 0, 4) + "\n"
        with open(self.path, "a") as f:
            f.write(full[:20])
        n, cur = count_tokens(self.path, cur)
        self.assertEqual(n, 0)
        with open(self.path, "a") as f:
            f.write(full[20:])
        n, cur = count_tokens(self.path, cur)
        self.assertEqual(n, 7)

    def test_bad_json_skipped(self):
        with open(self.path, "w") as f:
            f.write("not json\n" + line("msg_1", 1, 2, 3) + "\n")
        n, _ = count_tokens(self.path, Cursor())
        self.assertEqual(n, 6)

    def test_missing_file(self):
        cur = Cursor(5, "x")
        self.assertEqual(count_tokens(self.path, cur), (0, cur))

    def test_token_read_window(self):
        self.assertEqual(MAX_READ, 4 * 1024 * 1024)
        pad = json.dumps({"type": "user", "message": {"content": "x" * 1000}})
        n_lines = 0
        with open(self.path, "w") as f:
            i = 0
            while f.tell() < 9 * 1024 * 1024:
                f.write(pad + "\n")
                if i % 100 == 0:
                    f.write(line("m%d" % i, 1, 0, 1) + "\n")
                    n_lines += 1
                i += 1
        size = os.path.getsize(self.path)
        cur, total, calls = Cursor(), 0, 0
        while cur.offset < size:
            before = cur.offset
            n, cur = count_tokens(self.path, cur)
            self.assertLessEqual(cur.offset - before, MAX_READ)
            self.assertGreater(cur.offset, before)
            total += n
            calls += 1
        self.assertEqual(calls, 3)
        self.assertEqual(total, 2 * n_lines)

    def test_window_reads_at_most_max(self):
        import builtins
        from unittest import mock
        with open(self.path, "w") as f:
            f.write((line("m", 1, 0, 1) + "\n") * 100_000)
        sizes = []
        real_open = builtins.open

        def spy_open(*a, **k):
            fh = real_open(*a, **k)
            orig = fh.read

            def read(n=-1):
                data = orig(n)
                sizes.append(len(data))
                return data
            fh.read = read
            return fh
        with mock.patch("builtins.open", spy_open):
            count_tokens(self.path, Cursor())
        self.assertTrue(sizes)
        self.assertLessEqual(max(sizes), MAX_READ)

    def test_oversized_line_skipped(self):
        with open(self.path, "w") as f:
            f.write("x" * (MAX_READ + 10) + "\n" + line("m1", 1, 2, 3) + "\n")
        cur, total = Cursor(), 0
        for _ in range(3):
            n, cur = count_tokens(self.path, cur)
            total += n
        self.assertEqual(total, 6)
        self.assertEqual(cur.offset, os.path.getsize(self.path))
