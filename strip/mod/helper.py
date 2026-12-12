"""Helper for the Herdr team mod. Read-only.

    python3 -I helper.py feed <transcript.jsonl> [--lines N]

Prints a JSON list [{t, kind, text}] of the latest activity in a Claude
transcript: kind is read, edit, run, output or say. Never thinking blocks or
text the user typed. Any problem prints [] and exits 0.
"""
import json
import os
import sys
from datetime import datetime

TAIL = 1024 * 1024  # bytes read from the end of the transcript
MAXTEXT = 200
READ_TOOLS = {"Read": "Read", "Grep": "Search", "Glob": "Search"}
EDIT_TOOLS = {"Edit": "Edit", "Write": "Write", "NotebookEdit": "Edit"}


def clip(s) -> str:
    s = " ".join(str(s).split())
    return s if len(s) <= MAXTEXT else s[: MAXTEXT - 1] + "…"


def stamp(obj):
    ts = obj.get("timestamp")
    if not isinstance(ts, str):
        return None
    try:
        return int(datetime.fromisoformat(ts.replace("Z", "+00:00")).timestamp() * 1000)
    except ValueError:
        return None


def tail_lines(path: str) -> list[bytes]:
    if not path.endswith(".jsonl") or not os.path.isfile(path):
        return []
    try:
        with open(path, "rb") as f:
            size = f.seek(0, os.SEEK_END)
            start = max(0, size - TAIL)
            f.seek(start)
            data = f.read(TAIL)
    except OSError:
        return []
    lines = data.split(b"\n")
    if start > 0:
        lines = lines[1:]  # the first line is cut
    return lines


def result_text(content) -> str:
    if isinstance(content, str):
        return content
    if isinstance(content, list):
        return " ".join(b.get("text", "") for b in content
                        if isinstance(b, dict) and b.get("type") == "text" and isinstance(b.get("text"), str))
    return ""


def entries(obj):
    msg = obj.get("message")
    if not isinstance(msg, dict):
        return
    content = msg.get("content")
    if not isinstance(content, list):  # a string is a typed prompt
        return
    t = stamp(obj)
    kind = obj.get("type")
    for b in content:
        if not isinstance(b, dict):
            continue
        bt = b.get("type")
        if kind == "assistant" and bt == "text" and isinstance(b.get("text"), str):
            if b["text"].strip():
                yield {"t": t, "kind": "say", "text": clip(b["text"])}
        elif kind == "assistant" and bt == "tool_use":
            name = b.get("name")
            inp = b.get("input") if isinstance(b.get("input"), dict) else {}
            if name in READ_TOOLS:
                arg = inp.get("file_path") or inp.get("pattern") or ""
                yield {"t": t, "kind": "read", "text": clip(f"{READ_TOOLS[name]} {arg}")}
            elif name in EDIT_TOOLS:
                arg = inp.get("file_path") or inp.get("notebook_path") or ""
                yield {"t": t, "kind": "edit", "text": clip(f"{EDIT_TOOLS[name]} {arg}")}
            elif isinstance(name, str) and name.lower() == "bash":
                cmd = str(inp.get("command") or "").strip().split("\n")[0]
                yield {"t": t, "kind": "run", "text": clip("$ " + cmd)}
        elif kind == "user" and bt == "tool_result":
            text = next((ln for ln in result_text(b.get("content")).splitlines() if ln.strip()), "")
            if text:
                yield {"t": t, "kind": "output", "text": clip(text)}


def feed(path: str, n: int) -> list:
    out = []
    for raw in tail_lines(path):
        try:
            obj = json.loads(raw)
        except (ValueError, RecursionError):
            continue
        if isinstance(obj, dict):
            out.extend(entries(obj))
    return out[-n:] if n > 0 else []


def main(argv: list[str]) -> int:
    result = []
    try:
        if len(argv) >= 2 and argv[0] == "feed":
            n = 40
            if "--lines" in argv:
                i = argv.index("--lines")
                n = max(0, min(int(argv[i + 1]), 500))
            result = feed(argv[1], n)
    except (ValueError, IndexError, OSError):
        result = []
    print(json.dumps(result, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
