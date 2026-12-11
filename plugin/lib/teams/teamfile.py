"""Load and validate a project's team/team.toml and team/members/<id>.md."""
from __future__ import annotations

import json
import os
import re
import tomllib
from dataclasses import dataclass, field

FINISH_MODES = ("merge", "pr")
KINDS = ("leader", "builder", "checker")
TIERS = ("strong", "balanced", "fast")
TIER_MODEL = {"strong": "opus", "balanced": "sonnet", "fast": "haiku"}
RUNNERS = ("host", "claude", "codex", "copilot")
BASE_MARKER = "<!-- base above, project below -->"
ID_RE = re.compile(r"^[a-z0-9][a-z0-9-]*$")
VERSION_RE = re.compile(r"^\d+\.\d+\.\d+$")


@dataclass
class Member:
    id: str
    name: str
    role: str
    kind: str
    tier: str
    runner: str = "host"
    base: str = ""


@dataclass
class Check:
    name: str
    run: str


@dataclass
class Routine:
    name: str
    agent: str


@dataclass
class Team:
    repo: str
    base_version: str = ""
    project: str = ""
    finish: str = ""
    share_status: bool = False
    repos: list[str] = field(default_factory=list)
    plans_dir: str = ""
    members: list[Member] = field(default_factory=list)
    checks: list[Check] = field(default_factory=list)
    routines: list[Routine] = field(default_factory=list)
    errors: list[str] = field(default_factory=list)


def member_file(repo: str, member_id: str) -> str:
    return os.path.join(repo, "team", "members", f"{member_id}.md")


def find_repo_root(path: str) -> str | None:
    cur = os.path.abspath(path)
    while True:
        if os.path.exists(os.path.join(cur, ".git")):
            return cur
        parent = os.path.dirname(cur)
        if parent == cur:
            return None
        cur = parent


def _str(v) -> str:
    return v if isinstance(v, str) else ""


def _tables(data: dict, key: str, errors: list[str]) -> list[dict]:
    raw = data.get(key, [])
    if not isinstance(raw, list) or not all(isinstance(x, dict) for x in raw):
        errors.append(f"team.toml: [[{key}]] must be an array of tables")
        return []
    return raw


def load_team(repo: str) -> Team | None:
    path = os.path.join(repo, "team", "team.toml")
    if not os.path.isfile(path):
        return None
    team = Team(repo=repo)
    try:
        with open(path, "rb") as f:
            data = tomllib.load(f)
    except (tomllib.TOMLDecodeError, OSError, UnicodeDecodeError) as e:
        team.errors.append(f"team.toml: cannot parse: {e}")
        return team
    team.base_version = _str(data.get("base_version"))
    team.project = _str(data.get("project"))
    team.finish = _str(data.get("finish"))
    team.share_status = data.get("share_status") is True
    repos = data.get("repos", [])
    if isinstance(repos, list) and all(isinstance(r, str) for r in repos):
        team.repos = list(repos)
    else:
        team.errors.append("team.toml: repos must be a list of strings")
    team.plans_dir = _str(data.get("plans_dir"))
    for m in _tables(data, "member", team.errors):
        team.members.append(Member(_str(m.get("id")), _str(m.get("name")),
                                   _str(m.get("role")), _str(m.get("kind")), _str(m.get("tier")),
                                   _str(m.get("runner")) or "host", _str(m.get("base"))))
    for c in _tables(data, "check", team.errors):
        team.checks.append(Check(_str(c.get("name")), _str(c.get("run"))))
    for r in _tables(data, "routine", team.errors):
        team.routines.append(Routine(_str(r.get("name")), _str(r.get("agent"))))
    return team


def parse_front_matter(text: str) -> dict[str, str]:
    lines = text.splitlines()
    if not lines or lines[0].strip() != "---":
        return {}
    out: dict[str, str] = {}
    for line in lines[1:]:
        if line.strip() == "---":
            break
        if ": " in line:
            key, value = line.split(": ", 1)
            value = value.strip()
            if len(value) >= 2 and value[0] == '"' and value[-1] == '"':
                value = value[1:-1]
            out[key.strip()] = value
    return out


def check_team(repo: str, base_members: str | None = None) -> list[str]:
    """Problems with the team in repo. base_members: the plugin's base/members dir,
    used to check each member's `base` names an existing base file."""
    team = load_team(repo)
    old = os.path.exists(os.path.join(repo, ".claude", "team.toml"))
    moved = [".claude/team.toml: team definition moved to team/team.toml"] if old else []
    if team is None:
        return moved + ([] if old else ["team/team.toml: file not found"])
    problems = list(team.errors)
    if team.errors and not (team.base_version or team.members):
        return problems + moved
    if not VERSION_RE.match(team.base_version):
        problems.append(f"team.toml: base_version must be X.Y.Z, got {team.base_version!r}")
    if team.finish not in FINISH_MODES:
        problems.append(f"team.toml: finish must be 'merge' or 'pr', got {team.finish!r}")
    if not team.plans_dir:
        problems.append("team.toml: plans_dir must be non-empty")
    if not team.project:
        problems.append("team.toml: project must be non-empty")

    leaders = [m for m in team.members if m.role == "leader"]
    if len(leaders) != 1:
        problems.append(f"team.toml: exactly one member must have role \"leader\", found {len(leaders)}")
    elif leaders[0].id != "borje" or leaders[0].name != "Börje":
        problems.append("team.toml: the leader must have id \"borje\" and name \"Börje\"")

    seen: set[str] = set()
    for m in team.members:
        label = m.id or "(no id)"
        if not ID_RE.match(m.id):
            problems.append(f"team.toml: member id {m.id!r} must match ^[a-z0-9][a-z0-9-]*$")
            continue
        if m.id in seen:
            problems.append(f"team.toml: duplicate member id {m.id!r}")
        seen.add(m.id)
        for fld in ("name", "role"):
            if not getattr(m, fld):
                problems.append(f"team.toml: member {label} has empty {fld}")
        if m.kind not in KINDS:
            problems.append(f"team.toml: member {label} kind must be one of {', '.join(KINDS)}, got {m.kind!r}")
        elif (m.kind == "leader") != (m.role == "leader"):
            problems.append(f"team.toml: member {label}: only the leader has kind \"leader\"")
        if m.tier not in TIERS:
            problems.append(f"team.toml: member {label} tier must be one of {', '.join(TIERS)}, got {m.tier!r}")
        if m.runner not in RUNNERS:
            problems.append(f"team.toml: member {label} runner must be one of {', '.join(RUNNERS)}, got {m.runner!r}")
        if m.base:
            if not ID_RE.match(m.base):
                problems.append(f"team.toml: member {label} base {m.base!r} must match ^[a-z0-9][a-z0-9-]*$")
            elif base_members and not os.path.isfile(os.path.join(base_members, f"{m.base}.md")):
                problems.append(f"team.toml: member {label} base {m.base!r} is not a base member file")
        rel = f"team/members/{m.id}.md"
        try:
            with open(member_file(repo, m.id), encoding="utf-8") as f:
                text = f.read()
        except FileNotFoundError:
            problems.append(f"{rel}: missing member file for member {m.id}")
            continue
        except (OSError, UnicodeDecodeError) as e:
            problems.append(f"{rel}: cannot read: {e}")
            continue
        if BASE_MARKER not in text.splitlines():
            problems.append(f"{rel}: missing line {BASE_MARKER}")

    from .generate import stale  # lazy: generate imports this module
    problems += [f"{rel}: out of date, run team.py generate" for rel in stale(repo)]

    spath = os.path.join(repo, ".claude", "settings.json")
    try:
        with open(spath, encoding="utf-8") as f:
            settings = json.load(f)
        if not isinstance(settings, dict) or settings.get("agent") != "borje":
            problems.append('.claude/settings.json: "agent" must be "borje"')
    except FileNotFoundError:
        problems.append(".claude/settings.json: file not found")
    except (json.JSONDecodeError, OSError, UnicodeDecodeError) as e:
        problems.append(f".claude/settings.json: cannot parse: {e}")

    for r in team.routines:
        if r.agent != "general-purpose":
            problems.append(f"team.toml: routine {r.name!r} must have agent = \"general-purpose\"")
    names: set[str] = set()
    for c in team.checks:
        if c.name in names:
            problems.append(f"team.toml: duplicate check name {c.name!r}")
        names.add(c.name)
    return problems + moved


def _read_bytes(path: str) -> bytes | None:
    try:
        with open(path, "rb") as f:
            return f.read()
    except OSError:
        return None


def _settings_agent(repo: str):
    raw = _read_bytes(os.path.join(repo, ".claude", "settings.json"))
    if raw is None:
        return None
    try:
        data = json.loads(raw.decode("utf-8"))
    except (ValueError, UnicodeDecodeError):
        return None
    return data.get("agent") if isinstance(data, dict) else None


def _team_files(repo: str) -> list[str]:
    out = ["team/team.toml"]
    for sub, suffix in (("team/members", ".md"), (".claude/agents", ".md"),
                        (".github/agents", ".agent.md")):
        d = os.path.join(repo, *sub.split("/"))
        if os.path.isdir(d):
            out += [f"{sub}/{n}" for n in os.listdir(d) if n.endswith(suffix)]
    return out


def drift(repo_a: str, repo_b: str) -> list[str]:
    """Relative paths whose team files differ or exist on one side only."""
    rels = sorted(set(_team_files(repo_a)) | set(_team_files(repo_b)))
    out = [r for r in rels
           if _read_bytes(os.path.join(repo_a, r)) != _read_bytes(os.path.join(repo_b, r))]
    if _settings_agent(repo_a) != _settings_agent(repo_b):
        out.append(".claude/settings.json#agent")
    return out
