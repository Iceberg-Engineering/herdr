"""Local team activity state, one JSON file per Claude Code session.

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

from .planstatus import active_plan, parse_plan_status
from .steps import describe_step
from .teamfile import find_repo_root, load_team
from .tokens import Cursor, count_tokens

LEADER = "borje"
RECOUNT_MS = 15_000
SID_RE = re.compile(r"^[A-Za-z0-9._-]{1,128}$")
AGENT_TOOLS = ("Agent", "Task")


def state_dir() -> str:
    base = os.environ.get("XDG_STATE_HOME") or os.path.expanduser("~/.local/state")
    return os.path.join(base, "herdr-teams")


@contextlib.contextmanager
def locked(sdir: str):
    os.makedirs(sdir, exist_ok=True)
    with open(os.path.join(sdir, "lock"), "a") as f:
        fcntl.flock(f, fcntl.LOCK_EX)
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
            "counted_at": None}


def _new_session(sid: str, repo: str, now_ms: int) -> dict:
    team = load_team(repo)
    project = (team.project if team else "") or os.path.basename(repo)
    return {"session_id": sid, "repo": repo, "project": project, "main_type": None,
            "kind": "session", "started_by": getpass.getuser(), "started": now_ms,
            "last_event": now_ms, "ended": None, "plan": None,
            "main": _run(now_ms, "waiting"), "runs": {}, "pending": []}


def _recount(run: dict, now_ms: int) -> None:
    path = run.get("transcript")
    if not isinstance(path, str) or not path:
        return
    c = run.get("cursor") or {}
    added, cur = count_tokens(path, Cursor(int(c.get("offset", 0)), str(c.get("last_id", ""))))
    run["tokens"] = int(run.get("tokens") or 0) + added
    run["cursor"] = {"offset": cur.offset, "last_id": cur.last_id}
    run["counted_at"] = now_ms


def session_tokens(s: dict) -> int:
    return int(s["main"].get("tokens") or 0) + sum(
        int(r.get("tokens") or 0) for r in s["runs"].values())


def _sub_run(s: dict, aid: str, atype, now_ms: int) -> dict:
    run = s["runs"].get(aid)
    if run is None:
        run = _run(now_ms, "working")
        run["type"] = atype if isinstance(atype, str) and atype else "agent"
        s["runs"][aid] = run
    return run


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
        if isinstance(atype, str) and atype:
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
        main["status"] = "waiting"
    elif name == "UserPromptSubmit":
        main["status"] = "working"
    elif name == "PreToolUse":
        tool = ev.get("tool_name")
        tool = tool if isinstance(tool, str) else ""
        inp = ev.get("tool_input")
        inp = inp if isinstance(inp, dict) else {}
        target = _sub_run(s, aid, atype, now_ms) if aid else main
        target["status"] = "working"
        target["step"] = describe_step(tool, inp)
        if aid is None and tool in AGENT_TOOLS:
            s["pending"].append({"tool_use_id": ev.get("tool_use_id"),
                                 "subagent_type": inp.get("subagent_type"),
                                 "description": inp.get("description")})
        counted = main.get("counted_at")
        if counted is None or now_ms - counted >= RECOUNT_MS:
            _recount(main, now_ms)
    elif name == "SubagentStart" and aid:
        run = _sub_run(s, aid, atype, now_ms)
        if run.get("task") is None:
            run["task"] = _take_pending(s, atype)
    elif name == "SubagentStop" and aid:
        run = _sub_run(s, aid, atype, now_ms)
        run["status"] = "done"
        run["ended"] = now_ms
        tp = ev.get("agent_transcript_path")
        if isinstance(tp, str) and tp:
            if tp != run.get("transcript"):
                run["cursor"] = {"offset": 0, "last_id": ""}
                run["tokens"] = 0
            run["transcript"] = tp
        _recount(run, now_ms)
    elif name == "Stop":
        main["status"] = "waiting"
        _recount(main, now_ms)
        _append_history(sdir, s, now_ms)
    elif name == "Notification":
        target = s["runs"].get(aid) if aid else None
        (target or main)["status"] = "waiting"
    elif name == "SessionEnd":
        s["ended"] = now_ms
        _recount(main, now_ms)
        for run in [main, *s["runs"].values()]:
            if run["status"] != "done":
                run["status"] = "done"
                run["ended"] = now_ms


def record(event: dict, now_ms: int, sdir: str) -> bool:
    """Apply one hook payload. False when nothing was written. May raise."""
    if not isinstance(event, dict):
        return False
    sid = event.get("session_id")
    cwd = event.get("cwd")
    if not isinstance(sid, str) or not SID_RE.match(sid) or sid in (".", ".."):
        return False
    path = session_path(sdir, sid)
    repo = find_repo_root(cwd) if isinstance(cwd, str) and cwd else None
    in_team = repo is not None and os.path.isfile(os.path.join(repo, ".claude", "team.toml"))
    if not in_team and not os.path.exists(path):
        return False
    with locked(sdir):
        s = read_json(path, None)
        if not isinstance(s, dict) or "main" not in s:
            if not in_team:
                return False
            s = _new_session(sid, repo, now_ms)
        _apply(sdir, s, event, now_ms)
        write_json(path, s)
    return True
