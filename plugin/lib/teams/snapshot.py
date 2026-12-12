"""Build status.json, the file the Herdr strip reads, from the local state."""
from __future__ import annotations

import contextlib
import getpass
import os

from .outputs import named
from .planstatus import active_plan
from .state import counts_tokens, is_copilot, locked, read_json, session_tokens, write_json
from .teamfile import COPILOT_TIER_MODEL, TIER_MODEL, load_team

VERSION = 1
STALE_MS = 12 * 3_600_000
PRUNE_MS = 7 * 24 * 3_600_000
HISTORY = 20
HISTORY_KEYS = ("project", "feature", "outcome", "tokens", "ended", "outputs")


def _read_head(path: str) -> str | None:
    try:
        with open(path, encoding="utf-8") as f:
            return f.read().strip()
    except (OSError, UnicodeDecodeError):
        return None


def branch(repo: str) -> str | None:
    git = os.path.join(repo, ".git")
    if os.path.isfile(git):
        line = _read_head(git) or ""
        if not line.startswith("gitdir:"):
            return None
        gitdir = line[len("gitdir:"):].strip()
        git = gitdir if os.path.isabs(gitdir) else os.path.join(repo, gitdir)
    head = _read_head(os.path.join(git, "HEAD")) or ""
    prefix = "ref: refs/heads/"
    return head[len(prefix):] if head.startswith(prefix) else None


def _member(mid, name, role, model, run, runner: str, counted: bool,
            copilot: bool = False) -> dict:
    """tokens is null when the session's tool reports none or when the member
    runs outside the host and never ran here as a sub-agent."""
    out = {"id": mid, "name": name, "role": role, "model": model, "runner": runner,
           "status": "idle", "task": None, "step": None, "started": None, "ended": None,
           "tokens": 0 if counted and runner == "host" else None, "transcript": None}
    if run:
        for k in ("status", "task", "step", "started", "ended", "transcript"):
            out[k] = run.get(k)
        out["tokens"] = int(run.get("tokens") or 0) if counted else None
    if copilot or not counted:
        out["transcript"] = None  # Copilot has no per-member transcript
    return out


def _merge_runs(runs: list[dict]) -> dict:
    """One member may have run several times: show the latest live run, sum tokens."""
    runs = sorted(runs, key=lambda r: r.get("started") or 0)
    live = [r for r in runs if r.get("status") != "done"]
    shown = dict((live or runs)[-1])
    shown["tokens"] = sum(int(r.get("tokens") or 0) for r in runs)
    return shown


def _copilot_tokens(s: dict, main_id: str) -> dict[str, int]:
    """Copilot tokens per member id, from the session log sums by agentId.

    The main agent ("" key) is the main member. A sub-agent run takes the sums
    of its own agent id if the log has it; otherwise its member takes the sums
    of log agents named like it (`subagent.started` agentName) that no run
    claims by id. Each agentId is counted for one member at most."""
    usage = s.get("copilot_usage")
    usage = usage if isinstance(usage, dict) else {}
    names = s.get("copilot_agents")
    names = names if isinstance(names, dict) else {}
    out = {main_id: int(usage.get("") or 0)}
    claimed = {aid for aid in s["runs"] if aid in usage}
    unmatched = set()
    for aid, run in s["runs"].items():
        mid = run.get("type") or "agent"
        if aid in usage:
            out[mid] = out.get(mid, 0) + int(usage[aid] or 0)
        else:
            unmatched.add(mid)
    for mid in sorted(unmatched):
        for aid, n in usage.items():
            if aid and aid not in claimed and names.get(aid) == mid:
                out[mid] = out.get(mid, 0) + int(n or 0)
                claimed.add(aid)
    return out


def _members(s: dict, team) -> list[dict]:
    known = {m.id: m for m in (team.members if team else []) if m.id}
    by_type: dict[str, list[dict]] = {}
    for run in s["runs"].values():
        by_type.setdefault(run.get("type") or "agent", []).append(run)
    main_id = s.get("main_type") or "main"
    by_type.setdefault(main_id, []).append(s["main"])

    out = []
    order = list(known) + [t for t in by_type if t not in known]
    if main_id not in known:
        order.remove(main_id)
        order.insert(0, main_id)
    counted = counts_tokens(s)
    copilot = is_copilot(s)
    by_member = _copilot_tokens(s, main_id) if copilot else {}
    for mid in order:
        runs = by_type.get(mid)
        run = _merge_runs(runs) if runs else None
        if run is not None and copilot:
            run["tokens"] = by_member.get(mid, 0)
        m = known.get(mid)
        if m:
            runner = m.runner or "host"
            models = COPILOT_TIER_MODEL if s.get("tool") == "copilot" else TIER_MODEL
            model = models.get(m.tier) if runner == "host" else None
            out.append(_member(mid, m.name, m.role, model, run,
                               runner, counted, copilot))
        else:
            out.append(_member(mid, mid, "helper", None, run, "host", counted, copilot))
    return out


def _team_entry(s: dict) -> dict:
    repo = s["repo"]
    team = load_team(repo)
    found = active_plan(repo, team.plans_dir) if team and team.plans_dir else None
    rel, st = found if found else (None, None)
    # With no active plan, the last plan's output stays in view until its history entry is written.
    shown = rel if rel else (s.get("plan") if s.get("plan") != s.get("plan_recorded") else None)
    return {
        "tool": s.get("tool") or "claude",
        "session_id": s["session_id"], "project": s["project"], "repo": repo,
        "kind": s["kind"], "started_by": s["started_by"], "started": s["started"],
        "last_event": s["last_event"], "ended": s["ended"], "branch": branch(repo),
        "feature": (st["feature"] or None) if st else None,
        "phase": st["phase"] if st else None,
        "plan": rel,
        "parts": {"total": st["parts_total"], "done": st["parts_done"]} if st else None,
        "checks": st["checks"] if st else None,
        "needs_you": st["needs_you"] if st else None,
        "finish": st["finish"] if st else None,
        "tokens": session_tokens(s),
        "members": _members(s, team),
        # What this feature produced (all of it when no plan is active); local only, never shared.
        "outputs": named([o for o in s.get("outputs") or [] if isinstance(o, dict) and o.get("plan") == shown], team),
    }


def _sessions(sdir: str) -> list[dict]:
    d = os.path.join(sdir, "sessions")
    try:
        names = os.listdir(d)
    except OSError:
        return []
    out = []
    for n in names:
        if not n.endswith(".json") or n.startswith("."):
            continue
        s = read_json(os.path.join(d, n), None)
        if isinstance(s, dict) and isinstance(s.get("main"), dict) and isinstance(s.get("runs"), dict):
            out.append(s)
    return out


def _unused(s: dict) -> bool:
    """A Copilot session that never got a main-session prompt and ran no
    sub-agent (a bare start, a leftover from a manual test) is no team yet."""
    return is_copilot(s) and not s.get("prompted") and not s["runs"]


def build_snapshot(sdir: str, now_ms: int) -> dict:
    teams = []
    for s in _sessions(sdir):
        if now_ms - int(s.get("last_event") or 0) > STALE_MS or _unused(s):
            continue
        try:
            teams.append(_team_entry(s))
        except (KeyError, TypeError, ValueError, AttributeError):
            continue
    teams.sort(key=lambda t: t["last_event"] or 0, reverse=True)
    hist = read_json(os.path.join(sdir, "history.json"), [])
    hist = [h for h in hist if isinstance(h, dict)] if isinstance(hist, list) else []
    history = [{k: h.get(k) for k in HISTORY_KEYS} for h in reversed(hist[-HISTORY:])]
    return {"version": VERSION, "generated": now_ms, "user": getpass.getuser(),
            "teams": teams, "history": history}


def _prune(sdir: str, now_ms: int) -> None:
    d = os.path.join(sdir, "sessions")
    for s in _sessions(sdir):
        if now_ms - int(s.get("last_event") or 0) > PRUNE_MS:
            with contextlib.suppress(OSError):
                os.remove(os.path.join(d, s["session_id"] + ".json"))


def write_snapshot_locked(sdir: str, now_ms: int) -> None:
    """write_snapshot for a caller that already holds the state lock."""
    _prune(sdir, now_ms)
    write_json(os.path.join(sdir, "status.json"), build_snapshot(sdir, now_ms))


def write_snapshot(sdir: str, now_ms: int) -> None:
    with locked(sdir):
        write_snapshot_locked(sdir, now_ms)
