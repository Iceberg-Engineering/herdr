"""One-line description of what an agent is doing, from a tool call."""
import os
from urllib.parse import urlparse

MAX = 60


def _clip(s: str) -> str:
    return s if len(s) <= MAX else s[: MAX - 1] + "…"


def _s(v) -> str:
    return "" if v is None else str(v)


def _host(url) -> str:
    try:
        return urlparse(url).netloc
    except (ValueError, TypeError, AttributeError):
        return str(url)


def describe_step(tool_name: str, tool_input: dict) -> str:
    inp = tool_input if isinstance(tool_input, dict) else {}
    if isinstance(tool_name, str) and tool_name.lower() == "bash":  # Claude Bash, Copilot bash
        cmd = _s(inp.get("command")).strip().split("\n")[0]
        text = "running " + cmd
    elif tool_name in ("Edit", "Write", "NotebookEdit"):
        p = _s(inp.get("file_path") or inp.get("notebook_path"))
        text = "editing " + os.path.basename(p)
    elif tool_name == "Read":
        text = "reading " + os.path.basename(_s(inp.get("file_path")))
    elif tool_name in ("Grep", "Glob"):
        text = "searching " + _s(inp.get("pattern"))
    elif tool_name == "Agent":
        text = "starting " + _s(inp.get("subagent_type"))
    elif tool_name in ("WebFetch", "WebSearch"):
        url = inp.get("url")
        text = "looking up " + (_host(url) if url else _s(inp.get("query")))
    else:
        text = _s(tool_name)
    return _clip(text.rstrip())
