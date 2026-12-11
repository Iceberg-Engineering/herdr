---
name: create-team
description: Use when the user asks to create, set up or bootstrap a project team (Börje and members) in the current repo, existing or empty.
---

# Create a project team

You set up a committed agent team, led by Börje, in the current repo. The team is defined once in `team/` and turned into each tool's agent files by `team.py generate`. Do the steps in order. Nothing is committed before the user approves.

## First: a git repo

Run `git rev-parse --show-toplevel`. If it fails, the folder is not a git repo: tell the user that teams live in git repos (the team is committed there, and the status recorder ignores sessions in folders outside a git repo), and ask whether to run `git init` here. Never run `git init` unless the user says so; without a repo, stop.

## 0. Find the plugin

This file is `<plugin>/skills/create-team/SKILL.md`, so the plugin root is two levels above this skill's directory. If you were told this skill's base directory, use it. Otherwise find the plugin:

```
find ~/.claude/plugins ~/.copilot -path '*/bin/team.py' -path '*teams*' 2>/dev/null
```

If there are several matches, run `python3 -I <match> base-version` for each and use the one with the highest version. The plugin root is the directory above `bin/`. Below, `<plugin>` means that root:

- `<plugin>/base/members/<archetype>.md`: member texts (`borje`, `developer`, `reviewer`, `tester`, `hardware`, `firmware`, `designer`, `integration`, `docs`).
- `<plugin>/base/team.example.toml`: the team file format.
- `<plugin>/base/agents-md-section.md`: the `## Team` section for `AGENTS.md`.
- `<plugin>/bin/team.py`: always run it as `python3 -I <plugin>/bin/team.py ...`.

## 1. Read the repo

Read the languages, hardware or software, tests, CI, docs, `AGENTS.md`, any existing agent files (`.claude/agents/`, `.github/agents/`, `agents/`) and `.claude/settings.json`.

Decide: existing project or greenfield. It is **greenfield** when there are no source files beyond `README`, `LICENSE` and `.gitignore`. Greenfield goes to step 3, an existing project to step 2.

## 2. Existing project: propose the team

Propose, in one message:

- **Roster.** Börje (id `borje`, role `leader`, kind `leader`, tier `strong`) plus the members the project needs, from the base archetypes. Each member gets a personal first name, a role, a kind, a tier and a runner.
  - kind: `builder` for developer, hardware, firmware, docs; `checker` for reviewer, tester, designer, integration.
  - tier: `strong` for Börje and checkers, `balanced` for builders. `fast` only if the user asks.
  - runner: `host` for everyone by default (the member runs inside the tool Börje runs in). Run `command -v codex`; only if `codex` is on PATH, offer a second reviewer with `runner = "codex"` for a different perspective, and add it only if the user wants it. Likewise run `command -v agy`; only if `agy` is on PATH, and the user wants a second perspective, offer a reviewer with `runner = "antigravity"` on the same terms (if both are offered, still add only what the user wants). Never pick `claude` or `copilot` runners unless the user asks.
  - base: the base member file the member comes from (`reviewer`, `developer`, ...; `borje` for Börje).
  - id: lowercase ASCII form of the name (`Åsa` becomes `asa`), matching `^[a-z0-9][a-z0-9-]*$`.
- **Checks.** The project's verification commands (tests, lint, ERC/DRC), each with a unique name.
- **Finish mode.** `pr` if anyone else commits to the repo (look at `git log` authors), else `merge`.
- **share_status.** `false` unless the user asks for it.
- **plans_dir.** `docs/plans` unless the project already keeps plans elsewhere.
- **Routines** that run in this project, if any. Each runs as `general-purpose`.

Ask the user to adjust. Go on to step 4 when they approve.

## 3. Greenfield: plan the project first

1. Run a planning conversation with the user for the whole project: what it is, for whom, the main parts, what done looks like. Ask one question at a time.
2. When the plan reaches an area that needs expertise (a board, a UI, an integration), bring in a member for it from the archetypes and let it help shape that part. Use the same name, kind, tier and runner rules as step 2.
3. Write the plan to `<plans_dir>/<date>-project.md` (`docs/plans` unless the user says otherwise; date as `YYYY-MM-DD`).
4. The members who helped are the roster. Propose checks, finish mode (`merge` for a solo project), `share_status = false` and routines as in step 2. The user approves plan and team together.

## 4. Write the team files

Write only the neutral files by hand. Never write `.claude/agents/` or `.github/agents/` files yourself.

1. **`team/team.toml`**, in the format of `<plugin>/base/team.example.toml`. Set `base_version` to the output of `python3 -I <plugin>/bin/team.py base-version`. Set `project`, `finish`, `share_status`, `repos`, `plans_dir`, one `[[member]]` per member (`id`, `name`, `role`, `kind`, `tier`, `runner`, and `base = "<file stem>"` naming its base file, for example `base = "reviewer"`, and `base = "borje"` for Börje), the `[[check]]` entries and the `[[routine]]` entries (`agent = "general-purpose"`). Leave out the example's comments that do not apply. For a single repo, `repos = ["."]`. For a multi-repo team, `repos` lists every repo as a sibling path relative to the repo root, the current repo included, for example `["../disc_golf", "../disc_golf_sw"]`. Never use `"."` there: `team/team.toml` is the same file in every repo, so each path must point to the same repo from wherever it is read.
2. **`team/members/<id>.md`** for every member, Börje included. Copy `<plugin>/base/members/<base>.md` and fill the placeholders: `{{name}}`, `{{role}}`, `{{project}}`, `{{plans_dir}}`. Every base file has the line `<!-- base above, project below -->`. Keep everything above it exactly as the base has it, placeholders filled. Below it, replace the `## This project` stub with what this member needs to know here: for Börje what the project is, its main parts, where things live, the checks and anything the user told you; for other members their files, tools and conventions.
3. **`.claude/settings.json`**: set `"agent": "borje"`. Keep every other key as it is; create the file if it does not exist. This makes plain `claude` start as Börje. Copilot has no repo default agent; the `AGENTS.md` section tells people to start with `copilot --agent borje`.
4. **`AGENTS.md`**: add the `## Team` section from `<plugin>/base/agents-md-section.md` with `{{plans_dir}}` filled, or replace an existing `## Team` section with it. Create `AGENTS.md` if it does not exist.
5. **Old references.** Replace every reference to an earlier team in `AGENTS.md`, `CLAUDE.md`, READMEs and docs: `claude --agent leader`, old role names and old member names in their old roles.
6. **Replace an existing team**, before generating. If the repo already has a team the user named (an older agent setup), list its files and ask the user before deleting any of them. For eurobonus this includes `scripts/sync-agents.mjs`, `agents/` and `agent-names.md`. Old agent files in `.claude/agents/` or `.github/agents/` that are not members of the new team must go too, again after the user agrees. If `team.py check` reports that the team definition moved, move its content into `team/team.toml` and delete the old file.
7. **Generate** the tool files:

   ```
   python3 -I <plugin>/bin/team.py generate .
   ```

   It writes `.claude/agents/<id>.md` and `.github/agents/<id>.agent.md` for every member and prints their paths. If it prints problems, fix `team/` and run it again. A problem `exists and is not generated; move or delete it first` means a hand-written agent file is in the way: ask the user whether to move or delete it, then run it again.

## 5. Permission rules

Read the project's permission rules (for example `permissions` in `.claude/settings.json`, and any other tool's settings in the repo). Tell the user about every rule that conflicts with the finish mode: `merge` needs pushing a branch and fast-forwarding `main`; `pr` needs pushing a branch and opening a pull request. The user decides what to change. Do not change permission rules on your own.

## 6. Check

Run:

```
python3 -I <plugin>/bin/team.py check .
```

Fix every problem it prints and run it again until it prints `ok`. If a generated file is reported out of date, run `team.py generate` again; never edit generated files by hand.

For a multi-repo team (more than one entry in `repos`, each a sibling path relative to the repo root), write the same `team/` files, `.claude/settings.json` agent and `AGENTS.md` section to every repo in `repos`, run `team.py generate` and `team.py check` in each, then compare the current repo with every entry in `repos` that is not the current repo:

```
python3 -I <plugin>/bin/team.py drift . <entry>
```

It must print `same` for each of them.

## 7. Commit or open a PR

Ask the user: one commit, or a pull request. Then:

- Add files by name: `team/team.toml`, each `team/members/<id>.md`, each generated `.claude/agents/<id>.md` and `.github/agents/<id>.agent.md`, `.claude/settings.json`, `AGENTS.md`, the plan file for greenfield, and each file you changed or deleted in steps 4 and 5. Never use `git add -A` or `git add .`. Check `git status` before committing so nothing unexpected goes in.
- For a pull request, commit on a new branch (for example `chore/create-team`). Push it and open the pull request only when the user says so. Never push otherwise.
- For a multi-repo team, commit in every repo the same way.

Finish by telling the user how to start the team: plain `claude` in this repo, or `copilot --agent borje`.
