import json
import os
import shutil
import tempfile
import unittest

from teams.tokens import MAX_READ, Cursor, copilot_record_tokens, count_copilot_usage, count_tokens
from tests.helpers import FIXTURES

ADA = "0b6f9e8a-3c1d-4f7a-9e2b-5a1c2d3e4f50"
COPILOT_EVENTS = os.path.join(FIXTURES, "copilot_events.jsonl")


def usage_line(i, o, cr, cw, agent=None):
    ev = {"type": "session.usage_record", "data": {"usage": {
        "inputTokens": i, "outputTokens": o, "cacheReadTokens": cr, "cacheWriteTokens": cw}}}
    if agent:
        ev["agentId"] = agent
    return json.dumps(ev)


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


class CopilotTokenTests(unittest.TestCase):
    def setUp(self):
        d = tempfile.mkdtemp(prefix="teams-test-")
        self.addCleanup(shutil.rmtree, d, True)
        self.path = os.path.join(d, "events.jsonl")

    def test_record_rule(self):
        # input includes cache reads and writes: count input - cache reads + output
        self.assertEqual(copilot_record_tokens(
            {"inputTokens": 13605, "outputTokens": 22, "cacheReadTokens": 13533,
             "cacheWriteTokens": 69}), 94)
        self.assertEqual(copilot_record_tokens(
            {"inputTokens": 18731, "outputTokens": 146, "cacheReadTokens": 0,
             "cacheWriteTokens": 18728}), 18877)
        self.assertEqual(copilot_record_tokens({"outputTokens": 5}), 5)
        self.assertEqual(copilot_record_tokens({}), 0)
        self.assertEqual(copilot_record_tokens({"inputTokens": 1, "cacheReadTokens": 50}), 0)
        self.assertEqual(copilot_record_tokens({"inputTokens": "7", "outputTokens": 2}), 2)
        self.assertEqual(copilot_record_tokens(None), 0)

    def test_fixture_sums_and_names(self):
        usage, agents, cur = count_copilot_usage(COPILOT_EVENTS, Cursor())
        self.assertEqual(usage, {None: 18877 + 198, ADA: 13579 + 94})
        self.assertEqual(agents, {ADA: "ada"})
        self.assertEqual(cur.offset, os.path.getsize(COPILOT_EVENTS))

    def test_cursor_continuation(self):
        shutil.copy(COPILOT_EVENTS, self.path)
        _, _, cur = count_copilot_usage(self.path, Cursor())
        usage, agents, cur2 = count_copilot_usage(self.path, cur)
        self.assertEqual((usage, agents), ({}, {}))
        self.assertEqual(cur2.offset, cur.offset)
        full = usage_line(100, 10, 40, 5, ADA) + "\n"
        with open(self.path, "a") as f:
            f.write(full[:15])
        usage, _, cur3 = count_copilot_usage(self.path, cur2)
        self.assertEqual(usage, {})
        self.assertEqual(cur3.offset, cur2.offset)
        with open(self.path, "a") as f:
            f.write(full[15:] + usage_line(3, 4, 0, 0) + "\n")
        usage, _, cur4 = count_copilot_usage(self.path, cur3)
        self.assertEqual(usage, {ADA: 70, None: 7})
        self.assertEqual(cur4.offset, os.path.getsize(self.path))

    def test_missing_file(self):
        cur = Cursor(5, "")
        self.assertEqual(count_copilot_usage(self.path, cur), ({}, {}, cur))

    def test_bad_lines_skipped(self):
        with open(self.path, "w") as f:
            f.write("not json\n[1, 2]\n"
                    '{"type": "session.usage_record", "data": "x"}\n'
                    '{"type": "session.usage_record", "data": {"usage": [1]}}\n'
                    '{"type": "subagent.started", "agentId": 5, "data": {"agentName": "x"}}\n'
                    '{"type": "subagent.started", "agentId": "a", "data": {"agentName": 7}}\n'
                    + usage_line(10, 1, 0, 0, agent=7) + "\n")
        usage, agents, _ = count_copilot_usage(self.path, Cursor())
        self.assertEqual(usage, {None: 11})
        self.assertEqual(agents, {})

    def test_read_window(self):
        pad = json.dumps({"type": "assistant.message", "data": {"content": "x" * 1000}})
        n = 0
        with open(self.path, "w") as f:
            i = 0
            while f.tell() < 9 * 1024 * 1024:
                f.write(pad + "\n")
                if i % 100 == 0:
                    f.write(usage_line(1, 1, 0, 0) + "\n")
                    n += 1
                i += 1
        size = os.path.getsize(self.path)
        cur, total, calls = Cursor(), 0, 0
        while cur.offset < size:
            before = cur.offset
            usage, _, cur = count_copilot_usage(self.path, cur)
            self.assertLessEqual(cur.offset - before, MAX_READ)
            self.assertGreater(cur.offset, before)
            total += sum(usage.values())
            calls += 1
        self.assertEqual(calls, 3)
        self.assertEqual(total, 2 * n)

    def test_oversized_line_skipped(self):
        with open(self.path, "w") as f:
            f.write("x" * (MAX_READ + 10) + "\n" + usage_line(1, 2, 0, 0) + "\n")
        cur, total = Cursor(), 0
        for _ in range(3):
            usage, _, cur = count_copilot_usage(self.path, cur)
            total += sum(usage.values())
        self.assertEqual(total, 3)
        self.assertEqual(cur.offset, os.path.getsize(self.path))
