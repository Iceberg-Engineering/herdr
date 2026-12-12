#!/usr/bin/env python3
"""Install the Herdr `team` mod and `team` layout (copy of main + strip block)."""
import argparse
import copy
import json
import os
import shutil
import subprocess
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
MOD_SRC = os.path.join(HERE, "mod")
MARKER = "herdr-teams"
BLOCK = {"id": "team", "type": "block", "size": {"px": 104}, "min": 60, "max": 420,
         "content": {"mod": "team"}}


def find(node, nid):
    if isinstance(node, dict):
        if node.get("id") == nid:
            return node
        for c in node.get("children", []):
            r = find(c, nid)
            if r:
                return r
    return None


def main_version(main):
    v = main.get("version")
    if v:
        return v
    try:
        out = subprocess.run(["herdr-app", "--version"], capture_output=True, text=True).stdout
        return out.split()[-1]
    except (OSError, IndexError):
        return "unknown"


def build_layout(main):
    work = find(main, "work")
    kids = work.get("children") if work else None
    if not kids or not any(isinstance(k, dict) and k.get("id") == "tabs" for k in kids):
        return None
    team = copy.deepcopy(main)
    tk = find(team, "work")["children"]
    i = next(n for n, k in enumerate(tk) if k.get("id") == "tabs")
    tk.insert(i + 1, copy.deepcopy(BLOCK))
    out = {}
    for k, v in team.items():  # keep "id" first, like herdr's own clones
        out[k] = v
        if k == "id":
            out["installed_by"] = MARKER
            out["cloned_from"] = {"name": "main", "version": main_version(main)}
    return out


def fail(msg):
    print(f"error: {msg}", file=sys.stderr)
    return 1


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--herdr", default=os.path.expanduser("~/.config/herdr-app"))
    ap.add_argument("--dry-run", action="store_true")
    a = ap.parse_args()
    layouts = os.path.join(a.herdr, "layouts")
    main_path = os.path.join(layouts, "main.json")
    team_path = os.path.join(layouts, "team.json")
    try:
        with open(main_path) as f:
            main_layout = json.load(f)
    except (OSError, ValueError) as e:
        return fail(f"cannot read {main_path}: {e}")
    layout = build_layout(main_layout)
    if layout is None:
        return fail("main.json has no work/tabs nodes; unknown structure, nothing written")
    if os.path.exists(team_path):
        try:
            with open(team_path) as f:
                ours = json.load(f).get("installed_by") == MARKER
        except (OSError, ValueError, AttributeError):
            ours = False
        if not ours:
            return fail(f"{team_path} exists and was not written by this installer; nothing written")
    mod_dst = os.path.join(a.herdr, "mods", "team")
    pre = "would " if a.dry_run else ""
    if not a.dry_run:
        os.makedirs(mod_dst, exist_ok=True)
        for name in os.listdir(MOD_SRC):
            shutil.copy2(os.path.join(MOD_SRC, name), os.path.join(mod_dst, name))
        with open(team_path, "w") as f:
            json.dump(layout, f, indent=2)
            f.write("\n")
    print(f"{pre}copy {MOD_SRC}/* -> {mod_dst}")
    print(f"{pre}write {team_path} (main + team block after tabs, cloned from main {layout['cloned_from']['version']})")
    return 0


if __name__ == "__main__":
    sys.exit(main())
