"""Count tokens added to a Claude Code transcript since a cursor."""
import json
from dataclasses import dataclass

MAX_READ = 4 * 1024 * 1024  # bytes read per call; the next call continues


@dataclass
class Cursor:
    offset: int = 0
    last_id: str = ""


def count_tokens(path: str, cursor: Cursor) -> tuple[int, Cursor]:
    try:
        with open(path, "rb") as f:
            f.seek(cursor.offset)
            data = f.read(MAX_READ)
    except OSError:
        return 0, cursor
    end = data.rfind(b"\n") + 1  # only complete lines
    if end == 0 and len(data) == MAX_READ:
        # One line longer than the window: step over it. The rest of that line
        # is not valid JSON on the next call and is skipped there.
        return 0, Cursor(cursor.offset + len(data), cursor.last_id)
    total = 0
    last_id = cursor.last_id
    for raw in data[:end].split(b"\n"):
        try:
            obj = json.loads(raw)
        except ValueError:
            continue
        if not isinstance(obj, dict) or obj.get("type") != "assistant":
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
    return total, Cursor(cursor.offset + end, last_id)
