import os
import shutil
import tempfile

FIXTURES = os.path.join(os.path.dirname(os.path.abspath(__file__)), "fixtures")


def make_repo(fixture_name: str) -> str:
    """Copy a fixture into a fresh temp dir and add a fake .git. Caller cleans up."""
    tmp = tempfile.mkdtemp(prefix="teams-test-")
    repo = os.path.join(tmp, fixture_name)
    shutil.copytree(os.path.join(FIXTURES, fixture_name), repo)
    os.makedirs(os.path.join(repo, ".git"), exist_ok=True)
    with open(os.path.join(repo, ".git", "HEAD"), "w") as f:
        f.write("ref: refs/heads/main\n")
    return repo


PAYLOADS = os.path.join(FIXTURES, "payloads")
FULL_RUN = sorted(n for n in os.listdir(PAYLOADS) if n.endswith(".json"))
COPILOT_PAYLOADS = os.path.join(FIXTURES, "payloads_copilot")
COPILOT_RUN = sorted(n for n in os.listdir(COPILOT_PAYLOADS) if n.endswith(".json"))


def payload(name: str, repo: str, *, payloads: str = PAYLOADS, **overrides) -> dict:
    """Load <payloads>/<name> (default tests/fixtures/payloads), filling in {repo}
    and {fixtures}."""
    import json
    if not name.endswith(".json"):
        name += ".json"
    with open(os.path.join(payloads, name), encoding="utf-8") as f:
        text = f.read()
    text = text.replace("{repo}", repo).replace("{fixtures}", FIXTURES)
    data = json.loads(text)
    data.update(overrides)
    return data
