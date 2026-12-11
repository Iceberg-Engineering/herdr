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
