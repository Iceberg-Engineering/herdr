#!/usr/bin/env python3
"""Install the Herdr `team` mod and `team` layout (copy of main + strip block)."""
import argparse
import copy
import json
import os
import shutil
import subprocess
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
MOD_SRC = os.path.join(HERE, "mod")
MARKER = "herdr-teams"
MOD_EXT = (".js", ".json", ".py", ".svg", ".png")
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
        return None


def build_layout(main, version):
    work = find(main, "work")
    kids = work.get("children") if work else None
    if not kids or not any(isinstance(k, dict) and k.get("id") == "tabs" for k in kids):
        return None
    team = copy.deepcopy(main)
    tk = find(team, "work")["children"]
    i = next(n for n, k in enumerate(tk) if k.get("id") == "tabs")
    tk.insert(i + 1, copy.deepcopy(BLOCK))
    if not version:
        return team
    out = {}
    for k, v in team.items():  # keep "id" first, like herdr's own clones
        out[k] = v
        if k == "id":
            out["cloned_from"] = {"name": "main", "version": version}
    return out


def mod_files():
    """Regular source files of the mod; no directories, dotfiles or __pycache__."""
    return sorted(n for n in os.listdir(MOD_SRC)
                  if not n.startswith(".") and n.endswith(MOD_EXT) and n != "jsconfig.json"
                  and os.path.isfile(os.path.join(MOD_SRC, n))
                  and not os.path.islink(os.path.join(MOD_SRC, n)))


def read_json(path):
    try:
        with open(path) as f:
            return json.load(f)
    except (OSError, ValueError):
        return None


def fail(msg):
    print(f"error: {msg}", file=sys.stderr)
    return 1


def owned_files(install):
    """Plain file names recorded by a previous install, or None if not ours."""
    if not isinstance(install, dict) or install.get("installed_by") != MARKER:
        return None
    files = install.get("files")
    if not isinstance(files, list):
        return []
    return [f for f in files if isinstance(f, str) and f and os.path.basename(f) == f
            and f not in (".", "..")]


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--herdr", default="~/.config/herdr-app")
    ap.add_argument("--dry-run", action="store_true")
    a = ap.parse_args()
    herdr = os.path.expanduser(a.herdr)
    layouts = os.path.join(herdr, "layouts")
    main_path = os.path.join(layouts, "main.json")
    team_path = os.path.join(layouts, "team.json")
    mod_dst = os.path.join(herdr, "mods", "team")
    install_path = os.path.join(mod_dst, "install.json")
    for p in (team_path, mod_dst):
        if os.path.islink(p):
            return fail(f"{p} is a symlink; refusing, nothing written")
    main_layout = read_json(main_path)
    if not isinstance(main_layout, dict):
        return fail(f"cannot read {main_path}; nothing written")
    version = main_version(main_layout)
    layout = build_layout(main_layout, version)
    if layout is None:
        return fail("main.json has no work/tabs nodes; unknown structure, nothing written")
    previous = owned_files(read_json(install_path))
    if os.path.lexists(team_path):
        existing = read_json(team_path)
        work = find(existing, "work") if isinstance(existing, dict) else None
        has_block = bool(work) and BLOCK in work.get("children", [])
        if previous is None or not has_block:
            return fail(f"{team_path} exists and was not written by this installer; nothing written")
    if not version:
        print("warning: main version not found; cloned_from left out", file=sys.stderr)
    new_files = mod_files()
    stale = [f for f in (previous or []) if f not in new_files
             and f != "install.json" and os.path.lexists(os.path.join(mod_dst, f))]
    pre = "would " if a.dry_run else ""
    if not a.dry_run:
        os.makedirs(mod_dst, exist_ok=True)
        for name in new_files:
            shutil.copy2(os.path.join(MOD_SRC, name), os.path.join(mod_dst, name))
        for name in stale:
            os.remove(os.path.join(mod_dst, name))
        with open(install_path, "w") as f:
            json.dump({"installed_by": MARKER, "layout": "team", "files": new_files}, f, indent=2)
            f.write("\n")
        fd, tmp = tempfile.mkstemp(dir=layouts, prefix=".team.json.")
        try:
            with os.fdopen(fd, "w") as f:
                json.dump(layout, f, indent=2)
                f.write("\n")
            os.replace(tmp, team_path)
        except BaseException:
            if os.path.exists(tmp):
                os.remove(tmp)
            raise
    print(f"{pre}copy {MOD_SRC}/* -> {mod_dst}")
    for name in stale:
        print(f"{pre}remove stale {os.path.join(mod_dst, name)}")
    print(f"{pre}write {install_path}")
    print(f"{pre}write {team_path} (main + team block after tabs)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
