#!/usr/bin/env python3
"""Claude Code / Copilot CLI hook: record team activity and rewrite status.json.

Usage: record.py [--tool claude|copilot] [--event <HookEvent>]
  (default claude; payload on stdin). --event names the event when the payload
  has no hook_event_name (Copilot's SubagentStart sends none).

Never prints, never fails: output goes to devnull, every error is swallowed and
the process always exits 0 (Copilot denies the tool call when a PreToolUse hook
exits non-zero). Waits at most about 2 s for the state lock, then gives up.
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
    from teams.snapshot import write_snapshot_locked
    from teams.state import record, state_dir

    args = sys.argv[1:]
    opts = dict(zip(args[0::2], args[1::2]))
    tool = opts.get("--tool")
    tool = tool if tool in ("claude", "copilot") else "claude"
    event = json.loads(sys.stdin.buffer.read().decode("utf-8"))
    now_ms = int(time.time() * 1000)
    sdir = state_dir()
    record(event, now_ms, sdir, tool, after=lambda: write_snapshot_locked(sdir, now_ms),
           event_name=opts.get("--event"))
except BaseException:
    pass

os._exit(0)
