"""Helper for the Herdr team mod.

    python3 -I helper.py feed <transcript.jsonl> [--lines N]

Prints a JSON list [{t, kind, text}] of the latest activity in a Claude
transcript: kind is read, edit, run, output or say. Never thinking blocks or
text the user typed. Any problem prints [] and exits 0. Read-only.

    python3 -I helper.py share [--state DIR]

Shares the status of teams whose repo opted in (`share_status = true` in
team/team.toml) through the hidden ref refs/team-status/<login> of the repo's
remote, and fetches the others' refs into DIR/remote/<project>--<login>.json.
Writes only under DIR (default ~/.local/state/herdr-teams) and git objects and
refs/team-status refs; never the working tree, index, HEAD or branches.
Prints nothing; exits 0; a problem goes to DIR/share-error.txt (one line).
"""
import hashlib
import json
import os
import re
import signal
import subprocess
import sys
import time
import tomllib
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


# ---- share ---------------------------------------------------------------

PUSH_GAP_MS = 28000        # "about every 30 s": the mod's 30 s tick must not miss a slot
KEEPALIVE_MS = 5 * 60000   # unchanged status is pushed again so it never looks stale (10 min)
LOGIN_TTL = 24 * 3600
REMEMBER_MS = 7 * 24 * 3600 * 1000  # keep fetching a shared repo this long after its last local team
BUDGET = 18.0              # seconds; the mod kills the run at 20 s
GIT_TIMEOUT = 15.0
MAX_BLOB = 256 * 1024
MAX_STR = 300
LOGIN_RE = re.compile(r"[A-Za-z0-9][A-Za-z0-9._-]{0,62}\Z")
SCRUB_IN = 4000  # free text is scrubbed from at most this many chars, then clipped
# Paths: only tokens that start a word with /, ~/, ./ or ../ ("putt/drive" stays).
PATH_RE = re.compile(r"(?<![^\s'\"`(\[=,;])(?:~|\.{0,2})/[^\s'\"`]+")
WIN_PATH_RE = re.compile(r"\b[A-Za-z]:\\\S+")
FILE_URL_RE = re.compile(r"file://\S+")
URL_CRED_RE = re.compile(r"\b([A-Za-z][A-Za-z0-9+.-]*://)[^/\s@]+@")
SECRET_RE = re.compile(
    r"gh[pousr]_\w{20,}|github_pat_\w+|sk-[\w-]{20,}|AKIA[0-9A-Z]{16}|xox[abprs]-[\w-]+"
    r"|-----BEGIN [A-Z ]+-----"
    r"|(?<![A-Za-z0-9+/=_-])(?:[0-9A-Fa-f]{32,}|[A-Za-z0-9+/_-]{32,}={0,2})(?![A-Za-z0-9+/=_-])")
REF_NS = "refs/team-status/"
TRACK_NS = "refs/remotes/team-status/"
TEAM_KEYS = ("project", "feature", "phase", "parts", "checks", "needs_you", "finish", "tokens",
             "started", "last_event", "started_by", "members")
MEMBER_KEYS = ("id", "name", "role", "status", "task", "started", "tokens")
IDENT = {"GIT_AUTHOR_NAME": "herdr-teams", "GIT_AUTHOR_EMAIL": "herdr-teams@localhost",
         "GIT_COMMITTER_NAME": "herdr-teams", "GIT_COMMITTER_EMAIL": "herdr-teams@localhost"}


class ShareError(Exception):
    pass


def now_ms() -> int:
    return int(time.time() * 1000)


def write_atomic(path: str, text: str) -> None:
    os.makedirs(os.path.dirname(path), exist_ok=True)
    tmp = f"{path}.{os.getpid()}.tmp"
    try:
        with open(tmp, "w", encoding="utf-8") as f:
            f.write(text)
        os.replace(tmp, path)
    except OSError:
        try:
            os.remove(tmp)
        except OSError:
            pass
        raise


def read_json(path: str, default):
    try:
        with open(path, encoding="utf-8") as f:
            return json.load(f)
    except (OSError, ValueError, RecursionError):
        return default


class Runner:
    """Runs commands without a terminal, prompts or a run past the deadline."""

    def __init__(self, budget: float):
        self.deadline = time.monotonic() + budget
        env = dict(os.environ)
        for k in ("SSH_ASKPASS", "GIT_DIR", "GIT_WORK_TREE", "GIT_INDEX_FILE"):
            env.pop(k, None)
        env.update({"GIT_TERMINAL_PROMPT": "0", "GIT_ASKPASS": "false", "SSH_ASKPASS_REQUIRE": "never",
                    "GCM_INTERACTIVE": "never", "LC_ALL": "C"})
        self.env = env

    def run(self, args, cwd=None, input=None, timeout=GIT_TIMEOUT, env=None) -> str:
        left = self.deadline - time.monotonic()
        if left <= 0.5:
            raise ShareError("out of time")
        try:
            p = subprocess.Popen(args, cwd=cwd, env={**self.env, **(env or {})},
                                 stdin=subprocess.PIPE if input is not None else subprocess.DEVNULL,
                                 stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                                 start_new_session=True)  # no terminal to prompt on
        except OSError as e:
            raise ShareError(f"{args[0]}: {e.strerror or e}") from None
        try:
            out, err = p.communicate(input.encode() if input is not None else None, timeout=min(timeout, left))
        except subprocess.TimeoutExpired:
            try:
                os.killpg(p.pid, signal.SIGKILL)  # ssh and helpers too
            except OSError:
                pass
            p.communicate()
            raise ShareError(f"{' '.join(args[:2])} timed out") from None
        if p.returncode != 0:
            lines = [ln for ln in err.decode("utf-8", "replace").splitlines() if ln.strip()]
            msg = lines[-1].strip() if lines else f"exit {p.returncode}"
            raise ShareError(f"{' '.join(args[:2])}: {msg}")
        return out.decode("utf-8", "replace")

    def git(self, repo, *args, **kw) -> str:
        return self.run(["git", *args], cwd=repo, **kw)


# Shared JSON: only the fields of the Global Constraints, type-checked, clipped.

def _base(token: str, sep: str = "/") -> str:
    parts = [p for p in token.rstrip(sep).split(sep) if p]
    return parts[-1] if parts else ""


def scrub(s: str) -> str:
    """Free text minus paths (kept as basenames), URL credentials and secret-like tokens."""
    s = s[:SCRUB_IN]
    s = URL_CRED_RE.sub(r"\1", s)
    s = FILE_URL_RE.sub(lambda m: _base(m.group(0)[len("file://"):]), s)
    s = WIN_PATH_RE.sub(lambda m: _base(m.group(0), "\\"), s)
    s = PATH_RE.sub(lambda m: _base(m.group(0)), s)
    return SECRET_RE.sub("[redacted]", s)


def _s(v):
    return scrub(v)[:MAX_STR] if isinstance(v, str) else None


def _n(v):
    return v if isinstance(v, (int, float)) and not isinstance(v, bool) else None


def shared_team(t: dict) -> dict:
    out = {}
    for k in ("project", "feature", "phase", "finish", "started_by"):
        out[k] = _s(t.get(k))
    for k in ("tokens", "started", "last_event"):
        out[k] = _n(t.get(k))
    p = t.get("parts")
    out["parts"] = {"total": _n(p.get("total")), "done": _n(p.get("done"))} if isinstance(p, dict) else None
    c = t.get("checks")
    out["checks"] = ({scrub(str(k))[:60]: _s(v) for k, v in list(c.items())[:20]} if isinstance(c, dict) else None)
    ny = t.get("needs_you")
    out["needs_you"] = ({"member": _s(ny.get("member")), "question": _s(ny.get("question"))}
                        if isinstance(ny, dict) else None)
    members = t.get("members") if isinstance(t.get("members"), list) else []
    out["members"] = [{"id": _s(m.get("id")), "name": _s(m.get("name")), "role": _s(m.get("role")),
                       "status": _s(m.get("status")), "task": _s(m.get("task")),
                       "started": _n(m.get("started")), "tokens": _n(m.get("tokens"))}
                      for m in members[:30] if isinstance(m, dict)]
    return out


def load_toml(repo: str) -> dict:
    try:
        with open(os.path.join(repo, "team", "team.toml"), "rb") as f:
            data = tomllib.load(f)
        return data if isinstance(data, dict) else {}
    except (OSError, tomllib.TOMLDecodeError, UnicodeDecodeError):
        return {}


def file_name(s: str) -> str:
    return re.sub(r"[^A-Za-z0-9._-]", "_", s)[:60].lstrip(".") or "project"


def share_target(run: Runner, repo: str, cache: dict):
    """(remote repo, project) for a team repo that opted in, else None."""
    if repo in cache:
        return cache[repo]
    cache[repo] = None
    data = load_toml(repo)
    if data.get("share_status") is not True:
        return None
    repos = data.get("repos")
    entries = [r for r in repos if isinstance(r, str)] if isinstance(repos, list) else []
    for e in entries or ["."]:
        path = os.path.normpath(os.path.join(repo, e))
        if not os.path.isdir(path):
            continue
        try:
            top = run.git(path, "rev-parse", "--show-toplevel", timeout=5).strip()
            if os.path.realpath(top) != os.path.realpath(path):
                continue  # a folder inside some other repo: never walk up to it
            run.git(path, "remote", "get-url", "origin", timeout=5)
        except ShareError:
            continue
        project = data.get("project") if isinstance(data.get("project"), str) and data.get("project") else \
            os.path.basename(path)
        cache[repo] = (path, project)
        return cache[repo]
    raise ShareError(f"{os.path.basename(repo)}: no repo with an origin to share through")


def get_login(run: Runner, state: str, repo: str | None) -> str | None:
    path = os.path.join(state, "login")
    try:
        if time.time() - os.path.getmtime(path) < LOGIN_TTL:
            with open(path, encoding="utf-8") as f:
                login = f.read().strip()
            if valid_login(login):
                return login
    except OSError:
        pass
    try:
        login = run.run(["gh", "api", "user", "-q", ".login"], timeout=5).strip()
        if valid_login(login):
            write_atomic(path, login + "\n")
            return login
    except ShareError:
        pass
    try:
        email = run.git(repo, "config", "user.email", timeout=5).strip() if repo else ""
    except ShareError:
        email = ""
    local = email.split("@", 1)[0]
    if valid_login(local):
        try:
            write_atomic(path, local + "\n")
        except OSError:
            pass
        return local
    return None


def valid_login(s: str) -> bool:
    return bool(LOGIN_RE.match(s)) and ".." not in s and not s.endswith(".lock")


def delete_ref(run: Runner, repo: str, login: str) -> None:
    if not valid_login(login):
        raise ShareError(f"refusing to delete the ref of a bad login {login[:40]!r}")
    try:
        run.git(repo, "push", "--quiet", "--no-verify", "origin", f":{REF_NS}{login}")
    except ShareError as e:
        if "does not exist" not in str(e):
            raise


def push(run: Runner, repo: str, login: str, doc: dict) -> None:
    text = json.dumps(doc, ensure_ascii=False, sort_keys=True, indent=1) + "\n"
    blob = run.git(repo, "hash-object", "-w", "--stdin", input=text).strip()
    tree = run.git(repo, "mktree", input=f"100644 blob {blob}\tstatus.json\n").strip()
    commit = run.git(repo, "commit-tree", tree, "-m", "team status", env=IDENT).strip()
    run.git(repo, "push", "--quiet", "--force", "--no-verify", "origin", f"{commit}:{REF_NS}{login}")


def fetch(run: Runner, repo: str, project: str, me: str | None, state: str, written: list) -> list:
    """Fetch the others' refs; write their files; drop files of logins gone. Returns written names."""
    run.git(repo, "fetch", "--quiet", "--prune", "--no-tags", "--no-write-fetch-head",
            "--no-auto-maintenance", "--no-recurse-submodules", "origin", f"+{REF_NS}*:{TRACK_NS}*")
    refs = run.git(repo, "for-each-ref", "--format=%(refname) %(objectname)", TRACK_NS, timeout=5)
    prefix = file_name(project) + "--"
    rdir = os.path.join(state, "remote")
    keep = []
    for line in refs.splitlines():
        ref, _, _sha = line.partition(" ")
        login = ref[len(TRACK_NS):]
        if not valid_login(login) or login == me:
            continue
        try:
            if int(run.git(repo, "cat-file", "-s", f"{ref}:status.json", timeout=5).strip()) > MAX_BLOB:
                continue
            doc = json.loads(run.git(repo, "cat-file", "blob", f"{ref}:status.json", timeout=5))
        except (ShareError, ValueError, RecursionError):
            continue
        if not isinstance(doc, dict) or not isinstance(doc.get("teams"), list):
            continue
        teams = [shared_team(t) for t in doc["teams"][:10] if isinstance(t, dict)]
        for i, t in enumerate(teams):
            t["session_id"] = f"{t.get('project') or project}-{i}"  # local key only, never shared
        name = prefix + file_name(login) + ".json"
        status = {"version": _n(doc.get("version")) or 1, "generated": _n(doc.get("generated")),
                  "teams": teams, "history": []}
        write_atomic(os.path.join(rdir, name), json.dumps({"login": login, "status": status}, ensure_ascii=False))
        keep.append(name)
    for name in written:
        if name.startswith(prefix) and name not in keep:
            try:
                os.remove(os.path.join(rdir, name))
            except OSError:
                pass
    return keep


def share(state: str) -> str | None:
    """One run. Returns the first problem, or None."""
    run = Runner(BUDGET)
    errors = []
    t = now_ms()
    st_path = os.path.join(state, "share-state.json")
    st = read_json(st_path, {})
    st = st if isinstance(st, dict) else {}
    last = st.get("pushed") if isinstance(st.get("pushed"), dict) else {}
    known = st.get("repos") if isinstance(st.get("repos"), dict) else {}
    written = st.get("written") if isinstance(st.get("written"), dict) else {}

    status = read_json(os.path.join(state, "status.json"), {})
    teams = status.get("teams") if isinstance(status, dict) and isinstance(status.get("teams"), list) else []
    groups: dict[str, dict] = {}  # remote repo -> {project, teams}
    cache: dict = {}
    for team in teams:
        if not isinstance(team, dict) or not isinstance(team.get("repo"), str):
            continue
        try:
            target = share_target(run, team["repo"], cache)
        except ShareError as e:
            errors.append(str(e))
            continue
        if not target:
            continue
        path, project = target
        g = groups.setdefault(path, {"project": project, "teams": []})
        known[path] = {"project": project, "seen": t}
        if team.get("ended") is None:
            g["teams"].append(shared_team(team))

    for path in list(known):
        k = known[path]
        if not isinstance(k, dict) or not isinstance(k.get("seen"), int) or t - k["seen"] > REMEMBER_MS \
                or not os.path.isdir(path):
            old = written.pop(path, [])
            for name in old if isinstance(old, list) else []:
                try:
                    os.remove(os.path.join(state, "remote", name))
                except OSError:
                    pass
            known.pop(path)

    me = None
    if known:
        me = get_login(run, state, next(iter(groups), None) or next(iter(known)))
        if me is None:
            errors.insert(0, "no login: gh is not signed in and git has no user.email")

    for path, k in (known.items() if me else ()):  # without a login our own ref looks like another's
        project = k.get("project") if isinstance(k.get("project"), str) else os.path.basename(path)
        g = groups.get(path)
        active = bool(g and g["teams"])
        prev = last.get(path) if isinstance(last.get(path), dict) else {}
        retire = [x for x in prev.get("retire", []) if isinstance(x, str) and valid_login(x)] \
            if isinstance(prev.get("retire"), list) else []
        old_login = prev.get("login") if isinstance(prev.get("login"), str) and valid_login(prev["login"]) \
            else None
        if old_login and (not active or old_login != me):
            # Opted out, ended or a new login: take our old status down, once.
            if old_login not in retire:
                retire.append(old_login)
            prev = {}
        if active:
            retire = [x for x in retire if x != me]
        for who in list(retire):
            try:
                delete_ref(run, path, who)
                retire.remove(who)
            except ShareError as e:
                errors.append(f"{project}: {e}")
        prev = {**prev, "retire": retire}
        last[path] = prev
        if active:
            doc_teams = sorted(g["teams"], key=lambda x: x.get("started") or 0)
            body = json.dumps(doc_teams, sort_keys=True)
            digest = hashlib.sha256(body.encode()).hexdigest()
            needs = hashlib.sha256(json.dumps([x["needs_you"] for x in doc_teams], sort_keys=True)
                                   .encode()).hexdigest()
            gap = t - (prev.get("t") if isinstance(prev.get("t"), int) else 0)
            due = (not prev.get("login") or prev.get("needs") != needs or prev.get("login") != me
                   or (gap >= PUSH_GAP_MS and (prev.get("hash") != digest or gap >= KEEPALIVE_MS)))
            if due:
                try:
                    push(run, path, me, {"version": 1, "generated": t, "teams": doc_teams, "history": []})
                    last[path] = {"t": t, "hash": digest, "needs": needs, "login": me, "retire": retire}
                except ShareError as e:
                    errors.append(f"{project}: {e}")
        try:
            old = written.get(path) if isinstance(written.get(path), list) else []
            written[path] = fetch(run, path, project, me, state, old)
        except ShareError as e:
            errors.append(f"{project}: {e}")
        except OSError as e:
            errors.append(f"{project}: {e.strerror or e}")

    try:
        write_atomic(st_path, json.dumps({"pushed": last, "repos": known, "written": written}))
    except OSError as e:
        errors.append(f"state: {e.strerror or e}")
    return errors[0] if errors else None


def share_main(argv: list[str]) -> int:
    state = os.path.join(os.path.expanduser("~"), ".local", "state", "herdr-teams")
    if "--state" in argv:
        i = argv.index("--state")
        if i + 1 < len(argv):
            state = argv[i + 1]
    try:
        err = share(state)
    except Exception as e:  # never a traceback for the mod; the error file says what
        err = f"share failed: {type(e).__name__}: {e}"
    try:
        line = " ".join((err or "").split())[:300]
        path = os.path.join(state, "share-error.txt")
        if line or os.path.exists(path):
            write_atomic(path, line + "\n" if line else "")
    except OSError:
        pass
    return 0


def main(argv: list[str]) -> int:
    if argv[:1] == ["share"]:
        return share_main(argv[1:])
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
