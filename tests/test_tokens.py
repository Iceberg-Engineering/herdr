import json
import os
import shutil
import tempfile
import unittest

from teams.tokens import Cursor, count_tokens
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
