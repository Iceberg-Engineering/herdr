"""Load and validate a project's .claude/team.toml."""
from __future__ import annotations

import json
import os
import re
import tomllib
from dataclasses import dataclass, field

FINISH_MODES = ("merge", "pr")
BASE_MARKER = "<!-- base above, project below -->"
ID_RE = re.compile(r"^[a-z0-9][a-z0-9-]*$")
VERSION_RE = re.compile(r"^\d+\.\d+\.\d+$")


@dataclass
class Member:
    id: str
    name: str
    role: str
    model: str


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
    path = os.path.join(repo, ".claude", "team.toml")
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
                                   _str(m.get("role")), _str(m.get("model"))))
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


def check_team(repo: str) -> list[str]:
    team = load_team(repo)
    if team is None:
        return [".claude/team.toml: file not found"]
    problems = list(team.errors)
    if team.errors and not (team.base_version or team.members):
        return problems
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
        if m.id in seen:
            problems.append(f"team.toml: duplicate member id {m.id!r}")
        seen.add(m.id)
        for fld in ("name", "role", "model"):
            if not getattr(m, fld):
                problems.append(f"team.toml: member {label} has empty {fld}")
        if not m.id:
            continue
        rel = f".claude/agents/{m.id}.md"
        apath = os.path.join(repo, rel)
        if not os.path.isfile(apath):
            problems.append(f"{rel}: missing agent file for member {m.id}")
            continue
        try:
            with open(apath, encoding="utf-8") as f:
                text = f.read()
        except (OSError, UnicodeDecodeError) as e:
            problems.append(f"{rel}: cannot read: {e}")
            continue
        fm = parse_front_matter(text)
        if fm.get("name") != m.id:
            problems.append(f"{rel}: front matter name must be {m.id!r}, got {fm.get('name')!r}")
        prefix = f"{m.name} ({m.role})."
        if not fm.get("description", "").startswith(prefix):
            problems.append(f"{rel}: description must start with {prefix!r}")
        if m.id == "borje" and BASE_MARKER not in text.splitlines():
            problems.append(f"{rel}: missing line {BASE_MARKER}")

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
    return problems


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
    out = [".claude/team.toml"]
    adir = os.path.join(repo, ".claude", "agents")
    if os.path.isdir(adir):
        out += [f".claude/agents/{n}" for n in os.listdir(adir) if n.endswith(".md")]
    return out


def drift(repo_a: str, repo_b: str) -> list[str]:
    """Relative paths whose team files differ or exist on one side only."""
    rels = sorted(set(_team_files(repo_a)) | set(_team_files(repo_b)))
    out = [r for r in rels
           if _read_bytes(os.path.join(repo_a, r)) != _read_bytes(os.path.join(repo_b, r))]
    if _settings_agent(repo_a) != _settings_agent(repo_b):
        out.append(".claude/settings.json#agent")
    return out
