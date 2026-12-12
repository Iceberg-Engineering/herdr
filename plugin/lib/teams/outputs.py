"""What a finished tool call produced that the user may want to open: pull
requests, pushed branches, commits and published pages (claude.ai artifacts
and docs). Read from PostToolUse payloads; nothing is fetched."""
import re

LABEL_MAX = 120
TEXT_MAX = 200_000
BASH_TOOLS = ("Bash", "bash", "shell")
PR_RE = re.compile(r"https://github\.com/([\w.-]+)/([\w.-]+)/pull/(\d+)\b")
GH_PR_CREATE_RE = re.compile(r"\bgh\b[^;&|\n]*?\bpr\s+create\b")
GIT_COMMIT_RE = re.compile(r"\bgit(?:\s+-[Cc]\s+\S+)*\s+commit\b")
GIT_PUSH_RE = re.compile(r"\bgit(?:\s+-[Cc]\s+\S+)*\s+push\b")
COMMIT_LINE_RE = re.compile(r"^\[(.+?)(?: \(root-commit\))? ([0-9a-f]{7,40})\] (.+)$", re.M)
PUSH_TO_RE = re.compile(r"^To (\S+)$", re.M)
NEW_BRANCH_RE = re.compile(r"^ \* \[new branch\]\s+\S+ -> (\S+)$", re.M)
GITHUB_REMOTE_RE = re.compile(r"^(?:(?:git@)?github\.com:|ssh://(?:git@)?github\.com/|https://github\.com/)"
                              r"([\w.-]+)/([\w.-]+?)(?:\.git)?/?$")
PAGE_URL_RE = re.compile(r"https://claude\.ai/(?:artifact|doc|docs|public/artifacts)/[A-Za-z0-9_-]+")
# Tools that publish a page (not the ones that only read one).
# Claude Code names MCP tools mcp__<server>__<tool>; Copilot CLI <server>-<tool>.
PAGE_TOOL_RE = re.compile(r"^(?:mcp__)?.*(?:artifact|docs).*(?:__|-)(?:publish_\w+|edit_version|create\w*|batch)$", re.I)


def _text(v, out: list, budget: list) -> None:
    """Every string inside v, joined, up to TEXT_MAX characters."""
    if budget[0] <= 0:
        return
    if isinstance(v, str):
        out.append(v[:budget[0]])
        budget[0] -= len(v)
    elif isinstance(v, dict):
        for x in v.values():
            _text(x, out, budget)
    elif isinstance(v, list):
        for x in v:
            _text(x, out, budget)


def text_of(v) -> str:
    out: list = []
    _text(v, out, [TEXT_MAX])
    return "\n".join(out)


def _label(s: str) -> str:
    s = " ".join(s.split())
    return s if len(s) <= LABEL_MAX else s[:LABEL_MAX - 1] + "…"


def _item(kind: str, key: str, label: str, url) -> dict:
    return {"kind": kind, "key": key, "label": _label(label), "url": url}


def _from_bash(command: str, text: str) -> list[dict]:
    out = []
    if GIT_COMMIT_RE.search(command):
        for _branch, sha, subject in COMMIT_LINE_RE.findall(text):
            out.append(_item("commit", sha, sha + " " + subject, None))
    if GIT_PUSH_RE.search(command):
        to = PUSH_TO_RE.search(text)
        remote = to.group(1) if to else ""
        gh = GITHUB_REMOTE_RE.match(remote)
        for branch in NEW_BRANCH_RE.findall(text):
            if gh:
                owner, repo = gh.group(1), gh.group(2)
                out.append(_item("branch", f"github.com/{owner}/{repo}:{branch}", branch,
                                 f"https://github.com/{owner}/{repo}/tree/{branch}"))
            else:
                out.append(_item("branch", f"{remote}:{branch}", branch, None))
    if GH_PR_CREATE_RE.search(command):
        for owner, repo, num in PR_RE.findall(text):
            url = f"https://github.com/{owner}/{repo}/pull/{num}"
            out.append(_item("pr", url[len("https://"):], f"{repo} #{num}", url))
    return out


def _from_page_tool(inp: dict, text: str) -> list[dict]:
    title = None
    for k in ("title", "artifact_title"):
        if isinstance(inp.get(k), str) and inp[k].strip():
            title = inp[k]
            break
    if title is None:
        create = (inp.get("container") or {}).get("create") if isinstance(inp.get("container"), dict) else None
        if isinstance(create, dict) and isinstance(create.get("name"), str) and create["name"].strip():
            title = create["name"]
    out, seen = [], set()
    for url in PAGE_URL_RE.findall(text):
        if url not in seen:
            seen.add(url)
            out.append(_item("page", url, title or url, url))
    return out


def extract(tool_name, tool_input, tool_response) -> list[dict]:
    """The outputs of one finished tool call, in the order they appear; [] for anything unexpected."""
    if not isinstance(tool_name, str) or not tool_name or not isinstance(tool_input, dict):
        return []
    text = text_of(tool_response)
    if not text:
        return []
    if tool_name in BASH_TOOLS:
        command = tool_input.get("command")
        return _from_bash(command, text) if isinstance(command, str) else []
    if PAGE_TOOL_RE.match(tool_name):
        return _from_page_tool(tool_input, text)
    return []


def named(items, team) -> list[dict]:
    """Outputs for status.json, newest first: `by` (a member id) becomes the member's name."""
    names = {m.id: m.name for m in (team.members if team else []) if m.id}
    out = [{"kind": o.get("kind"), "label": o.get("label"), "url": o.get("url"),
            "by": names.get(o.get("by"), o.get("by")), "t": o.get("t")}
           for o in items if isinstance(o, dict)]
    return sorted(out, key=lambda o: o["t"] or 0, reverse=True)
