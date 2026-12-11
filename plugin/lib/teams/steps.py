"""One-line description of what an agent is doing, from a tool call."""
import os
from urllib.parse import urlparse

MAX = 60


def _clip(s: str) -> str:
    return s if len(s) <= MAX else s[: MAX - 1] + "…"


def describe_step(tool_name: str, tool_input: dict) -> str:
    inp = tool_input or {}
    if tool_name == "Bash":
        cmd = str(inp.get("command", "")).strip().split("\n")[0]
        text = "running " + cmd
    elif tool_name in ("Edit", "Write", "NotebookEdit"):
        p = inp.get("file_path") or inp.get("notebook_path") or ""
        text = "editing " + os.path.basename(p)
    elif tool_name == "Read":
        text = "reading " + os.path.basename(inp.get("file_path", ""))
    elif tool_name in ("Grep", "Glob"):
        text = "searching " + str(inp.get("pattern", ""))
    elif tool_name == "Agent":
        text = "starting " + str(inp.get("subagent_type", ""))
    elif tool_name in ("WebFetch", "WebSearch"):
        url = inp.get("url")
        text = "looking up " + (urlparse(url).netloc if url else str(inp.get("query", "")))
    else:
        text = tool_name
    return _clip(text.rstrip())
