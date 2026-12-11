#!/usr/bin/env python3
"""team.py: check a project's team file, compare teams across repos, or print the plugin base version."""
import argparse
import json
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "..", "lib"))

from teams.generate import GenerateError, write  # noqa: E402
from teams.teamfile import check_team, drift, find_repo_root  # noqa: E402


def main(argv=None) -> int:
    p = argparse.ArgumentParser(prog="team.py")
    sub = p.add_subparsers(dest="cmd", required=True)
    c = sub.add_parser("check", help="validate team/team.toml")
    c.add_argument("repo", nargs="?", default=".")
    g = sub.add_parser("generate", help="write Claude and Copilot agent files from team/")
    g.add_argument("repo", nargs="?", default=".")
    d = sub.add_parser("drift", help="compare team files across two repos")
    d.add_argument("repo_a")
    d.add_argument("repo_b")
    sub.add_parser("base-version", help="print the plugin version")
    args = p.parse_args(argv)

    if args.cmd == "base-version":
        with open(os.path.join(HERE, "..", ".claude-plugin", "plugin.json"), encoding="utf-8") as f:
            print(json.load(f)["version"])
        return 0

    if args.cmd == "drift":
        a = find_repo_root(args.repo_a) or os.path.abspath(args.repo_a)
        b = find_repo_root(args.repo_b) or os.path.abspath(args.repo_b)
        diffs = drift(a, b)
        print("\n".join(diffs) if diffs else "same")
        return 1 if diffs else 0

    repo = find_repo_root(args.repo) or os.path.abspath(args.repo)
    if args.cmd == "generate":
        try:
            paths, problems = write(repo)
        except GenerateError as e:
            print("\n".join(e.problems))
            return 1
        if paths:
            print("\n".join(paths))
        if problems:
            print("\n".join(problems))
            return 1
        return 0
    problems = check_team(repo, os.path.join(HERE, "..", "base", "members"))
    if problems:
        print("\n".join(problems))
        return 1
    print("ok")
    return 0


if __name__ == "__main__":
    sys.exit(main())
