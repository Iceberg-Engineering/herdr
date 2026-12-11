"""Local team activity state, one JSON file per Claude Code or Copilot CLI session.

Tokens come from Claude Code transcripts (one cursor per run) or, for Copilot,
from the session log $COPILOT_HOME/session-state/<session>/events.jsonl (one
cursor per session; sums kept by agentId in `copilot_usage`, "" = main agent,
and sub-agent names in `copilot_agents`).

Layout under state_dir():
  lock                     fcntl lock taken for every read-modify-write
  sessions/<session>.json  one session (see _new_session)
  history.json             finished plans, oldest first
  status.json              snapshot for the Herdr strip (snapshot.py)
"""
from __future__ import annotations

import contextlib
import fcntl
import getpass
import json
import os
import re
import tempfile
import time

from .planstatus import active_plan, parse_plan_status
from .steps import describe_step
from .teamfile import find_repo_root, load_team
from .tokens import Cursor, count_copilot_usage, count_tokens

LEADER = "borje"
RECOUNT_MS = 15_000
SID_RE = re.compile(r"^[A-Za-z0-9._-]{1,128}$")
AGENT_TOOLS = ("Agent", "Task")
DEFAULT_SUBAGENT = "general-purpose"
TOOLS = ("claude", "copilot")
LOCK_WAIT_S = 2.0
LOCK_POLL_S = 0.05
CAMEL_KEYS = {"sessionId": "session_id", "hookEventName": "hook_event_name",
              "toolName": "tool_name", "toolArgs": "tool_input",
              "agentId": "agent_id", "agentType": "agent_type",
              "agentName": "agent_name", "parentAgentId": "parent_agent_id",
              "transcriptPath": "transcript_path"}


class LockTimeout(Exception):
    """The state lock stayed taken for LOCK_WAIT_S."""


def state_dir() -> str:
    base = os.environ.get("XDG_STATE_HOME") or os.path.expanduser("~/.local/state")
    return os.path.join(base, "herdr-teams")


@contextlib.contextmanager
def locked(sdir: str):
    os.makedirs(sdir, exist_ok=True)
    with open(os.path.join(sdir, "lock"), "a") as f:
        deadline = time.monotonic() + LOCK_WAIT_S
        while True:
            try:
                fcntl.flock(f, fcntl.LOCK_EX | fcntl.LOCK_NB)
                break
            except BlockingIOError:
                if time.monotonic() >= deadline:
                    raise LockTimeout(sdir) from None
                time.sleep(LOCK_POLL_S)
        try:
            yield
        finally:
            fcntl.flock(f, fcntl.LOCK_UN)


def write_json(path: str, data) -> None:
    d = os.path.dirname(path)
    os.makedirs(d, exist_ok=True)
    fd, tmp = tempfile.mkstemp(dir=d, prefix=".tmp-", suffix=".json")
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            json.dump(data, f, ensure_ascii=False)
        os.replace(tmp, path)
    except BaseException:
        with contextlib.suppress(OSError):
            os.unlink(tmp)
        raise


def read_json(path: str, default):
    try:
        with open(path, encoding="utf-8") as f:
            return json.load(f)
    except (OSError, ValueError):
        return default


def session_path(sdir: str, sid: str) -> str:
    return os.path.join(sdir, "sessions", sid + ".json")


def _run(now_ms: int, status: str, transcript=None) -> dict:
    return {"status": status, "task": None, "step": None, "started": now_ms, "ended": None,
            "tokens": 0, "transcript": transcript, "cursor": {"offset": 0, "last_id": ""},
            "counted_at": None, "status_at": now_ms}


def _stale(run: dict, now_ms: int) -> bool:
    return now_ms < int(run.get("status_at") or 0)


def _set_status(run: dict, status: str, now_ms: int) -> None:
    """Async hooks can arrive out of order: a finished run stays finished, and an
    event older than the run's last status change does not override it."""
    if run.get("ended") is not None:
        return
    if _stale(run, now_ms):
        return
    run["status"] = status
    run["status_at"] = now_ms


def normalize(event: dict, tool: str) -> dict:
    """Bring a hook payload to the snake_case names the recorder uses.

    Claude Code payloads pass through unchanged. Copilot CLI payloads lose their
    `timestamp` (the recorder keeps its own clock), get camelCase keys renamed
    (only where the snake_case key is absent), `agent_name` as `agent_type`
    when that is missing, and a JSON-string `tool_input` parsed. Nothing is
    invented: no transcript path is added, and a camelCase payload without
    `hookEventName` keeps no event name."""
    if tool != "copilot" or not isinstance(event, dict):
        return event
    # camelCase keys are a fallback only: copilot-hooks.json uses PascalCase events.
    ev = {}
    for k, v in event.items():
        if k == "timestamp":
            continue
        key = CAMEL_KEYS.get(k, k)
        if key != k and key in event:
            continue
        ev[key] = v
    if not ev.get("agent_type") and isinstance(ev.get("agent_name"), str) and ev["agent_name"]:
        ev["agent_type"] = ev["agent_name"]
    inp = ev.get("tool_input")
    if isinstance(inp, str):
        try:
            ev["tool_input"] = json.loads(inp)
        except ValueError:
            pass
    return ev


def counts_tokens(s: dict) -> bool:
    """Token usage is read for both tools: Claude Code transcripts and Copilot
    CLI session logs."""
    return s.get("tool", "claude") in TOOLS


def is_copilot(s: dict) -> bool:
    return s.get("tool") == "copilot"


def copilot_home() -> str:
    return os.environ.get("COPILOT_HOME") or os.path.expanduser("~/.copilot")


def copilot_events_path(sid) -> str | None:
    """Copilot CLI's session log for a session id; None for an unsafe id."""
    if not isinstance(sid, str) or not SID_RE.match(sid) or sid in (".", ".."):
        return None
    return os.path.join(copilot_home(), "session-state", sid, "events.jsonl")


def _new_session(sid: str, repo: str, now_ms: int, tool: str = "claude") -> dict:
    team = load_team(repo)
    project = (team.project if team else "") or os.path.basename(repo)
    # A Copilot session is only created in a team repo and its root events carry
    # no agent type: its main agent is the leader.
    leader = tool == "copilot"
    s = {"session_id": sid, "tool": tool, "repo": repo, "project": project,
         "main_type": LEADER if leader else None,
         "kind": "team" if leader else "session", "started_by": getpass.getuser(), "started": now_ms,
         "last_event": now_ms, "ended": None, "plan": None,
         "main": _run(now_ms, "waiting"), "runs": {}, "pending": []}
    if leader:
        s.update(_copilot_counts())
    return s


def _copilot_counts() -> dict:
    return {"copilot_usage": {}, "copilot_agents": {},
            "copilot_cursor": {"offset": 0, "last_id": ""}, "copilot_counted_at": None}


def _counted_at(s: dict, run: dict):
    """When the tokens a recount would refresh were last counted: per run for
    Claude, per session for Copilot (one log for the whole session)."""
    return s.get("copilot_counted_at") if is_copilot(s) else run.get("counted_at")


def _recount_copilot(s: dict, now_ms: int) -> None:
    path = copilot_events_path(s.get("session_id"))
    if path is None:
        return
    for k in ("copilot_usage", "copilot_agents"):
        if not isinstance(s.get(k), dict):
            s[k] = {}
    c = s.get("copilot_cursor")
    c = c if isinstance(c, dict) else {}
    added, names, cur = count_copilot_usage(path, Cursor(int(c.get("offset", 0)), ""))
    usage = s["copilot_usage"]
    for aid, n in added.items():
        key = aid or ""
        usage[key] = int(usage.get(key) or 0) + n
    s["copilot_agents"].update(names)
    s["copilot_cursor"] = {"offset": cur.offset, "last_id": ""}
    s["copilot_counted_at"] = now_ms


def _recount(s: dict, run: dict, now_ms: int) -> None:
    if is_copilot(s):
        _recount_copilot(s, now_ms)
        return
    if not counts_tokens(s):
        return
    path = run.get("transcript")
    if not isinstance(path, str) or not path:
        return
    c = run.get("cursor") or {}
    added, cur = count_tokens(path, Cursor(int(c.get("offset", 0)), str(c.get("last_id", ""))))
    run["tokens"] = int(run.get("tokens") or 0) + added
    run["cursor"] = {"offset": cur.offset, "last_id": cur.last_id}
    run["counted_at"] = now_ms


def session_tokens(s: dict) -> int | None:
    if not counts_tokens(s):
        return None
    if is_copilot(s):
        usage = s.get("copilot_usage")
        return sum(int(v or 0) for v in usage.values()) if isinstance(usage, dict) else 0
    return int(s["main"].get("tokens") or 0) + sum(
        int(r.get("tokens") or 0) for r in s["runs"].values())


def _subagent_transcript(s: dict, ev: dict, aid: str) -> str | None:
    """Where Claude Code writes a sub-agent's transcript while it runs. Claude only."""
    if is_copilot(s):
        return None
    tp = ev.get("transcript_path")
    if not isinstance(tp, str) or not tp:
        tp = s["main"].get("transcript")
    if not isinstance(tp, str) or not tp:
        return None
    return os.path.join(os.path.dirname(tp), s["session_id"], "subagents", f"agent-{aid}.jsonl")


def _sub_run(s: dict, aid: str, atype, now_ms: int, ev: dict) -> dict:
    run = s["runs"].get(aid)
    if run is None:
        run = _run(now_ms, "working", _subagent_transcript(s, ev, aid))
        run["type"] = atype if isinstance(atype, str) and atype else "agent"
        s["runs"][aid] = run
    return run


def _fill_task(s: dict, stype: str, description) -> bool:
    """Give an Agent call's description to the oldest run of that type started in
    the current turn and still without a task (its SubagentStart, and maybe its
    SubagentStop, were processed first)."""
    since = int(s["main"].get("turn_started_at") or 0)
    waiting = [r for r in s["runs"].values()
               if r.get("type") == stype and r.get("task") is None
               and int(r.get("started") or 0) >= since]
    if not waiting:
        return False
    min(waiting, key=lambda r: r.get("started") or 0)["task"] = description or None
    return True


def _take_pending(s: dict, atype) -> str | None:
    for i, p in enumerate(s["pending"]):
        if p.get("subagent_type") == atype:
            del s["pending"][i]
            return p.get("description") or None
    return None


def _append_history(sdir: str, s: dict, now_ms: int) -> None:
    rel = s.get("plan")
    if not rel:
        return
    try:
        with open(os.path.join(s["repo"], rel), encoding="utf-8") as f:
            status = parse_plan_status(f.read())
    except (OSError, UnicodeDecodeError):
        return
    if not status or status["phase"] != "done":
        return
    hpath = os.path.join(sdir, "history.json")
    hist = read_json(hpath, [])
    if not isinstance(hist, list):
        hist = []
    if any(isinstance(h, dict) and h.get("repo") == s["repo"] and h.get("plan") == rel
           for h in hist):
        return
    hist.append({"project": s["project"], "feature": status["feature"] or None,
                 "outcome": status["outcome"] or "done", "tokens": session_tokens(s),
                 "ended": now_ms, "repo": s["repo"], "plan": rel,
                 "session_id": s["session_id"]})
    write_json(hpath, hist[-100:])


def _apply(sdir: str, s: dict, ev: dict, now_ms: int) -> None:
    name = ev.get("hook_event_name")
    aid = ev.get("agent_id")
    aid = aid if isinstance(aid, str) and aid else None
    atype = ev.get("agent_type")
    main = s["main"]
    s["last_event"] = now_ms

    if aid is None:
        if isinstance(atype, str) and atype and name not in ("SubagentStart", "SubagentStop"):
            s["main_type"] = atype
            s["kind"] = "team" if atype == LEADER else "session"
        tp = ev.get("transcript_path")
        if isinstance(tp, str) and tp and tp != main.get("transcript"):
            main["transcript"] = tp
            main["cursor"] = {"offset": 0, "last_id": ""}
            main["tokens"] = 0

    team = load_team(s["repo"])
    if team is not None:
        found = active_plan(s["repo"], team.plans_dir) if team.plans_dir else None
        if found:
            s["plan"] = found[0]

    if name == "SessionStart":
        _set_status(main, "waiting", now_ms)
    elif name == "UserPromptSubmit":
        if not _stale(main, now_ms):
            main["turn_started_at"] = now_ms
            s["pending"] = []
        _set_status(main, "working", now_ms)
    elif name == "PreToolUse":
        tool = ev.get("tool_name")
        tool = tool if isinstance(tool, str) else ""
        inp = ev.get("tool_input")
        inp = inp if isinstance(inp, dict) else {}
        target = _sub_run(s, aid, atype, now_ms, ev) if aid else main
        if target.get("ended") is None and not _stale(target, now_ms):
            _set_status(target, "working", now_ms)
            target["step"] = describe_step(tool, inp)
        if aid is None and tool in AGENT_TOOLS:
            stype = inp.get("subagent_type")
            stype = stype if isinstance(stype, str) and stype else DEFAULT_SUBAGENT
            if not _fill_task(s, stype, inp.get("description")):
                s["pending"].append({"tool_use_id": ev.get("tool_use_id"),
                                     "subagent_type": stype,
                                     "description": inp.get("description")})
        counted = _counted_at(s, target)
        if counted is None or now_ms - counted >= RECOUNT_MS:
            _recount(s, target, now_ms)
    elif name == "SubagentStart" and aid:
        run = _sub_run(s, aid, atype, now_ms, ev)
        if run.get("task") is None:
            run["task"] = _take_pending(s, atype)
    elif name == "SubagentStop" and aid:
        run = _sub_run(s, aid, atype, now_ms, ev)
        if run.get("ended") is None:
            run["status"] = "done"
            run["status_at"] = now_ms
            run["ended"] = now_ms
        tp = ev.get("agent_transcript_path")
        if isinstance(tp, str) and tp:
            if tp != run.get("transcript"):
                run["cursor"] = {"offset": 0, "last_id": ""}
                run["tokens"] = 0
            run["transcript"] = tp
        _recount(s, run, now_ms)
    elif name == "Stop":
        if not _stale(main, now_ms):
            s["pending"] = []
        _set_status(main, "waiting", now_ms)
        _recount(s, main, now_ms)
        _append_history(sdir, s, now_ms)
    elif name == "Notification":
        target = s["runs"].get(aid) if aid else None
        _set_status(target or main, "waiting", now_ms)
    elif name == "SessionEnd":
        s["ended"] = now_ms
        _recount(s, main, now_ms)
        for run in [main, *s["runs"].values()]:
            if run.get("ended") is None:
                run["status"] = "done"
                run["status_at"] = now_ms
                run["ended"] = now_ms


def record(event: dict, now_ms: int, sdir: str, tool: str = "claude", after=None) -> bool:
    """Apply one hook payload from `tool` (claude or copilot). False when nothing
    was written, also when the state lock stayed taken for LOCK_WAIT_S. `after()`,
    if given, runs once the session is written, still under the same lock (the
    hook writes status.json there, so one lock wait bounds it). May raise."""
    if not isinstance(event, dict):
        return False
    tool = tool if tool in TOOLS else "claude"
    event = normalize(event, tool)
    sid = event.get("session_id")
    cwd = event.get("cwd")
    if not isinstance(sid, str) or not SID_RE.match(sid) or sid in (".", ".."):
        return False
    path = session_path(sdir, sid)
    repo = find_repo_root(cwd) if isinstance(cwd, str) and cwd else None
    in_team = repo is not None and os.path.isfile(os.path.join(repo, "team", "team.toml"))
    if not in_team and not os.path.exists(path):
        return False
    try:
        with locked(sdir):
            s = read_json(path, None)
            if not isinstance(s, dict) or "main" not in s:
                if not in_team:
                    return False
                s = _new_session(sid, repo, now_ms, tool)
            _apply(sdir, s, event, now_ms)
            write_json(path, s)
            if after is not None:
                after()
    except LockTimeout:
        return False
    return True
