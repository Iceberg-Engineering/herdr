#!/usr/bin/env python3
"""Claude Code hook: record team activity and rewrite status.json.

Never blocks, never prints, never fails: output goes to devnull, every
error is swallowed and the process always exits 0.
"""
import os
import sys

try:
    _null = open(os.devnull, "w")
    sys.stdout = sys.stderr = _null
    os.dup2(_null.fileno(), 1)
    os.dup2(_null.fileno(), 2)
except BaseException:
    pass

try:
    import json
    import time

    sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "lib"))
    from teams.snapshot import write_snapshot
    from teams.state import record, state_dir

    event = json.loads(sys.stdin.buffer.read().decode("utf-8"))
    now_ms = int(time.time() * 1000)
    sdir = state_dir()
    if record(event, now_ms, sdir):
        write_snapshot(sdir, now_ms)
except BaseException:
    pass

os._exit(0)
