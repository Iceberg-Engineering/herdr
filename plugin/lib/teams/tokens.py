"""Count tokens added to a Claude Code transcript or a Copilot CLI session log
since a cursor. Both count input + cache writes + output, never cache reads."""
import json
from dataclasses import dataclass

MAX_READ = 4 * 1024 * 1024  # bytes read per call; the next call continues


@dataclass
class Cursor:
    offset: int = 0
    last_id: str = ""


def _read_lines(path: str, cursor: Cursor) -> tuple[list[bytes], int] | None:
    """The complete lines from cursor.offset, at most MAX_READ bytes, and the new
    offset. None when the file cannot be read."""
    try:
        with open(path, "rb") as f:
            f.seek(cursor.offset)
            data = f.read(MAX_READ)
    except OSError:
        return None
    end = data.rfind(b"\n") + 1  # only complete lines
    if end == 0 and len(data) == MAX_READ:
        # One line longer than the window: step over it. The rest of that line
        # is not valid JSON on the next call and is skipped there.
        return [], cursor.offset + len(data)
    return data[:end].split(b"\n"), cursor.offset + end


def _json_objects(lines: list[bytes]):
    for raw in lines:
        try:
            obj = json.loads(raw)
        except (ValueError, RecursionError):
            continue
        if isinstance(obj, dict):
            yield obj


def count_tokens(path: str, cursor: Cursor) -> tuple[int, Cursor]:
    read = _read_lines(path, cursor)
    if read is None:
        return 0, cursor
    lines, offset = read
    total = 0
    last_id = cursor.last_id
    for obj in _json_objects(lines):
        if obj.get("type") != "assistant":
            continue
        msg = obj.get("message")
        if not isinstance(msg, dict):
            continue
        mid = msg.get("id") or ""
        if mid and mid == last_id:
            continue
        usage = msg.get("usage")
        if not isinstance(usage, dict):
            continue
        for k in ("input_tokens", "cache_creation_input_tokens", "output_tokens"):
            v = usage.get(k)
            if isinstance(v, int):
                total += v
        if mid:
            last_id = mid
    return total, Cursor(offset, last_id)


def _int(v) -> int:
    return v if isinstance(v, int) and not isinstance(v, bool) else 0


def copilot_record_tokens(usage) -> int:
    """Tokens of one Copilot `session.usage_record`. Its inputTokens includes cache
    reads and writes, so input - cache reads + output (never below 0)."""
    if not isinstance(usage, dict):
        return 0
    return max(0, _int(usage.get("inputTokens")) - _int(usage.get("cacheReadTokens"))
               + _int(usage.get("outputTokens")))


def count_copilot_usage(path: str, cursor: Cursor
                        ) -> tuple[dict[str | None, int], dict[str, str], Cursor]:
    """Read a Copilot CLI `events.jsonl` from the cursor, like count_tokens.

    Returns token sums by top-level agentId (None: the main agent), the names of
    sub-agents seen in `subagent.started` events (agentId -> data.agentName),
    and the new cursor. Never raises; bad lines are skipped."""
    read = _read_lines(path, cursor)
    if read is None:
        return {}, {}, cursor
    lines, offset = read
    usage: dict[str | None, int] = {}
    agents: dict[str, str] = {}
    for obj in _json_objects(lines):
        kind = obj.get("type")
        data = obj.get("data")
        if not isinstance(data, dict):
            continue
        aid = obj.get("agentId")
        if kind == "session.usage_record":
            u = data.get("usage")
            if not isinstance(u, dict):
                continue
            key = aid if isinstance(aid, str) and aid else None
            usage[key] = usage.get(key, 0) + copilot_record_tokens(u)
        elif kind == "subagent.started":
            name = data.get("agentName")
            if isinstance(aid, str) and aid and isinstance(name, str) and name:
                agents[aid] = name
    return usage, agents, Cursor(offset, cursor.last_id)
