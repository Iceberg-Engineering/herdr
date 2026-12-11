"""Plan file front matter: the feature's phase, progress and open questions."""
import os

PHASES = {"planning", "building", "reviewing", "testing", "finishing", "done", "stopped"}
CLOSED = {"done", "stopped"}


def _int(v: str) -> int:
    try:
        return int(v)
    except ValueError:
        return 0


def parse_plan_status(text: str) -> dict | None:
    lines = text.split("\n")
    if not lines or lines[0].strip() != "---":
        return None
    fields = {}
    for ln in lines[1:]:
        if ln.strip() == "---":
            break
        key, sep, val = ln.partition(":")
        if sep:
            fields[key.strip()] = val.strip()
    else:
        return None
    phase = fields.get("phase", "")
    if phase not in PHASES:
        return None
    checks = {}
    for item in fields.get("checks", "").split():
        k, sep, v = item.partition("=")
        if sep:
            checks[k] = v
    needs = None
    if fields.get("needs_you"):
        member, _, question = fields["needs_you"].partition(":")
        needs = {"member": member.strip(), "question": question.strip()}
    return {
        "feature": fields.get("feature", ""),
        "phase": phase,
        "parts_total": _int(fields.get("parts_total", "0")),
        "parts_done": _int(fields.get("parts_done", "0")),
        "checks": checks,
        "needs_you": needs,
        "finish": fields.get("finish") or None,
        "outcome": fields.get("outcome") or None,
    }


def active_plan(repo: str, plans_dir: str) -> tuple[str, dict] | None:
    d = os.path.join(repo, plans_dir)
    try:
        names = [n for n in os.listdir(d) if n.endswith(".md")]
    except OSError:
        return None
    files = []
    for n in names:
        p = os.path.join(d, n)
        try:
            files.append((os.path.getmtime(p), n, p))
        except OSError:
            pass
    for _, _, p in sorted(files, reverse=True):
        try:
            with open(p, encoding="utf-8") as f:
                status = parse_plan_status(f.read())
        except (OSError, UnicodeDecodeError):
            continue
        if status and status["phase"] not in CLOSED:
            return os.path.relpath(p, repo), status
    return None
