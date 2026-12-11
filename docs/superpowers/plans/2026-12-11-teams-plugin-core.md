# Teams plugin core — Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Ship the `teams` Claude Code plugin (base template, `create team`, `update team`, team-file checker, and silent hooks that record team activity to a local status snapshot), and make the five routines independent of any project's default agent.

**Architecture:** The repo `Iceberg-Engineering/herdr` is a plugin marketplace (`herdr`) with one plugin (`teams`) in `plugin/`. Plain-Python modules in `plugin/lib/teams/` do all logic; two thin entry points in `plugin/bin/` call them (`record.py` from hooks, `team.py` for people and skills). Hooks only append to local state under `$XDG_STATE_HOME/herdr-teams/` and rewrite `status.json`, the contract that plan 2 (the Herdr strip) reads.

**Tech Stack:** Python ≥ 3.11 standard library only (`tomllib`, `json`, `fcntl`), `unittest`; Claude Code plugin format (`.claude-plugin/plugin.json`, `skills/`, `hooks/hooks.json`); bash for the routine launchers.

**Spec:** `docs/superpowers/specs/2026-12-11-project-teams-design.md` (approved 2026-12-11). This is plan 1 of 3: plan 2 is the Herdr strip and shared status refs; plan 3 is the moomin pilot.

## Global Constraints

- Hooks never block: every hook entry is `"async": true`; `record.py` always exits 0, never writes to stdout or stderr, and swallows every exception (spec §2 anti-goals, §5).
- Nothing edits `~/.claude/settings.json`; the plugin is installed only with Claude Code's own plugin commands (spec §2).
- A team works fully without the plugin: nothing in a project's committed files calls plugin scripts (spec §3.2).
- Python ≥ 3.11, standard library only; run Python as `python3 -I` from hooks.
- Marketplace name `herdr`, plugin name `teams`, first version `0.1.0`; the plugin version is the base version (spec §3.1).
- Leader: id `borje`, name `Börje`, role `leader`, model `opus` (spec §3.3).
- Every member has a personal name and a role; agent descriptions start `"<Name> (<role>)."` (spec §3.3).
- Finish modes are exactly `merge` and `pr` (spec §3.5).
- Phases are exactly `planning`, `building`, `checking`, `done`, plus `stopped` for an abandoned feature (spec §3.7).
- Routines run `claude --agent general-purpose` explicitly (spec §3.9).
- Commit locally after each task; never push or open PRs without asking Linus.

## Review Focus

1. The hook gets malformed stdin, an unknown event, or an unwritable state folder → it exits 0 with no output and leaves earlier state intact. (Task 6, `test_record_never_fails`.)
2. Two parallel sub-agents fire hooks at the same moment → no lost or corrupt session file. (Task 6, `test_concurrent_records`.)
3. A session in a folder without `.claude/team.toml` (every other project, `~`) → nothing is written and the hook returns quickly. (Task 6, `test_no_team_no_state`.)
4. A transcript with a half-written last line, repeated lines for one message, or non-JSON lines → tokens are neither double-counted nor lost on the next read. (Task 4, `test_partial_line`, `test_repeated_message_id`.)
5. A hand-edited team with a missing agent file, two leaders, or a wrong default agent → `team.py check` lists every problem, and the recorder still records the session using what it can read. (Task 2 `test_check_reports_all`, Task 6 `test_broken_team_still_records`.)

---

## File structure

```
.claude-plugin/marketplace.json        marketplace "herdr" → ./plugin
README.md                              what this repo is, install commands
plugin/.claude-plugin/plugin.json      plugin "teams" 0.1.0
plugin/hooks/hooks.json                async hooks → bin/record.py
plugin/bin/record.py                   hook entry point (never fails)
plugin/bin/team.py                     CLI: check | drift | base-version
plugin/lib/teams/__init__.py
plugin/lib/teams/teamfile.py           load + validate .claude/team.toml and agent files
plugin/lib/teams/planstatus.py         plan front matter; find active plan
plugin/lib/teams/tokens.py             incremental token count from transcripts
plugin/lib/teams/steps.py              tool call → one-line step text
plugin/lib/teams/state.py              event → session state; locking; history
plugin/lib/teams/snapshot.py           sessions → status.json
plugin/base/borje.md                   Börje's instructions (base part)
plugin/base/archetypes/*.md            member starting texts
plugin/base/team.example.toml
plugin/base/agents-md-section.md       text create team puts in AGENTS.md
plugin/base/CHANGELOG.md               base changes per version (read by update team)
plugin/skills/create-team/SKILL.md
plugin/skills/update-team/SKILL.md
tests/__init__.py                      puts plugin/lib on sys.path
tests/fixtures/                        sample repos, transcripts, hook payloads
tests/test_*.py
```

Test command for every task: `cd ~/dev/herdr && python3 -m unittest discover -s tests -t . -v`

---

### Task 1: Routines name their agent

Outside the repo; no commit. Spec §3.9, rollout step 1.

**Files:**
- Modify: `~/.config/moomin-routines/run.sh:35`
- Modify: `~/.config/fitness-meals-routines/run.sh:35-36`

- [ ] **Step 1: Copy both files** to `~/backups/routines-2026-12-11/` (same relative names).
- [ ] **Step 2: Edit moomin.** Line 35 becomes `-- claude --agent general-purpose --name "moomin-$routine $stamp" "${args[@]}" -- "$prompt"`.
- [ ] **Step 3: Edit Fitness.** The argument list after `"$routine"` becomes `"$routine" --agent general-purpose --name "fm-$routine $stamp" "${args[@]}" -- "$prompt"`.
- [ ] **Step 4: Verify.** Run `bash -n ~/.config/moomin-routines/run.sh && bash -n ~/.config/fitness-meals-routines/run.sh && grep -c -- '--agent general-purpose' ~/.config/moomin-routines/run.sh ~/.config/fitness-meals-routines/run.sh`. Expected: no syntax error, count 1 in each.
- [ ] **Step 5: Tell Linus** the change is in place; running a routine by hand is his call (it can change things).

---

### Task 2: Repo skeleton, team file format and `team.py check`

**Files:**
- Create: `.claude-plugin/marketplace.json`, `plugin/.claude-plugin/plugin.json`, `README.md` (stub; finished in Task 8)
- Create: `plugin/lib/teams/__init__.py`, `plugin/lib/teams/teamfile.py`, `plugin/bin/team.py`, `plugin/base/team.example.toml`
- Test: `tests/__init__.py`, `tests/test_teamfile.py`, `tests/fixtures/repo_ok/`, `tests/fixtures/repo_broken/`

**Interfaces:**
- Produces:
  - `find_repo_root(path: str) -> str | None` — nearest ancestor (inclusive) containing `.git` (dir or file).
  - `load_team(repo: str) -> Team | None` — `None` when `.claude/team.toml` is absent; never raises on a broken file (returns what it could read, with `Team.errors` filled).
  - `@dataclass Team: repo: str; base_version: str; project: str; finish: str; share_status: bool; repos: list[str]; plans_dir: str; members: list[Member]; checks: list[Check]; routines: list[Routine]; errors: list[str]`
  - `@dataclass Member: id: str; name: str; role: str; model: str`
  - `@dataclass Check: name: str; run: str` ; `@dataclass Routine: name: str; agent: str`
  - `check_team(repo: str) -> list[str]` — all problems, empty when valid.
  - `team.py check [REPO]` — prints `ok` and exits 0, or one problem per line and exits 1.
  - `team.py base-version` — prints the `version` from `plugin.json`.

Team file `.claude/team.toml` (copy into `plugin/base/team.example.toml` with comments):

```toml
base_version = "0.1.0"
project = "moomin_collection"
finish = "pr"                 # "merge" | "pr"
share_status = false
repos = ["."]                 # disc golf: [".", "../disc_golf_sw"]
plans_dir = "docs/plans"

[[member]]
id = "borje"
name = "Börje"
role = "leader"
model = "opus"

[[check]]
name = "tests"
run = "npm test"

[[routine]]
name = "moomin-sync"
agent = "general-purpose"
```

Validation rules for `check_team` (each failing rule adds one line naming the file):
1. `team.toml` parses; `base_version` is `X.Y.Z`; `finish` ∈ {`merge`,`pr`}; `plans_dir` and `project` non-empty.
2. Exactly one member with `role = "leader"`, and it has `id = "borje"`, `name = "Börje"`.
3. Member ids match `^[a-z0-9][a-z0-9-]*$` and are unique; every member has non-empty `name`, `role`, `model`.
4. For each member, `.claude/agents/<id>.md` exists, its front matter `name` equals the id, and its `description` (quotes stripped) starts with `"<name> (<role>)."`.
5. `.claude/agents/borje.md` contains the line `<!-- base above, project below -->`.
6. `.claude/settings.json` parses and has `"agent": "borje"`.
7. Every routine has `agent = "general-purpose"`.
8. Check names unique.

Front matter parsing: lines between the first two `---` lines, each `key: value` split at the first `": "`; values may be wrapped in `"…"`.

- [ ] **Step 1: Write fixtures.** `repo_ok/` (with `.git/` dir, valid team of `borje` + `ulla` hardware, matching agent files, settings) and `repo_broken/` (two leaders, `ulla.md` missing, settings `"agent": "leader"`, `finish = "auto"`).
- [ ] **Step 2: Write the failing tests** in `tests/test_teamfile.py`:
  - `test_ok_repo_has_no_problems`: `check_team(repo_ok) == []`.
  - `test_check_reports_all`: problems for `repo_broken` include, as substrings, `finish`, `leader`, `ulla.md`, `"agent"` — four separate lines.
  - `test_no_team_returns_none`: `load_team(tmpdir) is None`.
  - `test_broken_toml_does_not_raise`: a `team.toml` of `"= ="` gives a `Team` with non-empty `errors`.
  - `test_cli_exit_codes`: `subprocess.run([sys.executable, "-I", "plugin/bin/team.py", "check", repo])` exits 0 / 1 and prints `ok` for the good repo.
- [ ] **Step 3: Run; expect failures** (`ModuleNotFoundError: teams`).
- [ ] **Step 4: Implement** `teamfile.py`, `team.py` (`argparse`; adds `../lib` to `sys.path` from `__file__`), `marketplace.json` (`{"name":"herdr","owner":{"name":"Iceberg Engineering"},"plugins":[{"name":"teams","source":"./plugin","description":"Per-project agent teams led by Börje"}]}`), `plugin.json` (`{"name":"teams","version":"0.1.0","description":"Per-project agent teams led by Börje"}`), `tests/__init__.py`.
- [ ] **Step 5: Run tests; expect PASS.** Also run `claude plugin validate plugin` and `claude plugin validate .`; expect no errors.
- [ ] **Step 6: Commit** `feat: teams plugin skeleton and team file checker`.

---

### Task 3: `team.py drift` for teams spanning repos

**Files:** Modify `plugin/lib/teams/teamfile.py`, `plugin/bin/team.py`; Test `tests/test_drift.py`.

**Interfaces:**
- Consumes: `find_repo_root`.
- Produces: `drift(repo_a: str, repo_b: str) -> list[str]` — relative paths that differ or exist on one side only, comparing `.claude/team.toml`, every `.claude/agents/*.md`, and the `"agent"` value of `.claude/settings.json` (reported as `.claude/settings.json#agent`). `team.py drift A B` prints them and exits 1, or prints `same` and exits 0.

- [ ] **Step 1: Failing tests:** `test_identical_is_same` (two copies of `repo_ok` → `[]`); `test_changed_agent_file` (edit `ulla.md` in one → `[".claude/agents/ulla.md"]`); `test_extra_member_file` (add `kim.md` to one → contains `.claude/agents/kim.md`); `test_settings_other_keys_ignored` (different `permissions` but same agent → `[]`).
- [ ] **Step 2: Run; expect FAIL.**
- [ ] **Step 3: Implement** byte comparison for files; JSON compare for the agent key only.
- [ ] **Step 4: Run; expect PASS.**
- [ ] **Step 5: Commit** `feat: team drift check across repos`.

---

### Task 4: Plan status, tokens and step text

Three small pure modules the recorder uses.

**Files:** Create `plugin/lib/teams/planstatus.py`, `plugin/lib/teams/tokens.py`, `plugin/lib/teams/steps.py`; Test `tests/test_planstatus.py`, `tests/test_tokens.py`, `tests/test_steps.py`, `tests/fixtures/transcripts/`.

**Interfaces:**
- Produces:
  - `parse_plan_status(text: str) -> dict | None` — front matter at the very top of a plan file. Keys: `feature: str`, `phase: str`, `parts_total: int`, `parts_done: int`, `checks: dict[str,str]` (from `checks: review=pass tests=fail`; values `pending|pass|fail`), `needs_you: {"member": str, "question": str} | None` (from `needs_you: <member-id>: <question>`), `finish: str | None`, `outcome: str | None`. Unknown phase → `None` for the whole result.
  - `active_plan(repo: str, plans_dir: str) -> tuple[str, dict] | None` — newest-modified `*.md` in `plans_dir` whose status phase is not `done`/`stopped`; returns (relative path, status).
  - `@dataclass Cursor: offset: int = 0; last_id: str = ""`
  - `count_tokens(path: str, cursor: Cursor) -> tuple[int, Cursor]` — tokens added since `cursor`. Reads only complete lines from `cursor.offset`. For `type == "assistant"` lines, adds `input_tokens + cache_creation_input_tokens + output_tokens` from `message.usage` once per `message.id` (skip a line whose id equals `cursor.last_id`). Cache reads are not counted (decision: they re-read the same context and would dwarf the real work). Bad JSON lines are skipped. Missing file → `(0, cursor)`.
  - `describe_step(tool_name: str, tool_input: dict) -> str` — ≤ 60 chars: `Bash` → `running <command, first line>`; `Edit`/`Write`/`NotebookEdit` → `editing <basename>`; `Read` → `reading <basename>`; `Grep`/`Glob` → `searching <pattern>`; `Agent` → `starting <subagent_type>`; `WebFetch`/`WebSearch` → `looking up <host or query>`; anything else → the tool name. Truncate with `…`.

Plan front matter example (also goes into `borje.md`, Task 5):

```markdown
---
feature: daily-limit
phase: building
parts_total: 3
parts_done: 1
checks: review=pending tests=pending
needs_you: frontend: Which copy for the limit banner?
finish: merge
---
```

- [ ] **Step 1: Failing tests:**
  - `test_parse_full` (the example → exact dict), `test_no_front_matter_is_none`, `test_unknown_phase_is_none`, `test_needs_you_absent_is_none`.
  - `test_active_plan_skips_done` (two plans, newer one `done` → older returned), `test_active_plan_none`.
  - `test_counts_once_per_message` (fixture with two lines sharing `msg_1` usage 10/20/5 in/creation/out and cache_read 1000, one `msg_2` 1/0/2 → `38`), `test_repeated_message_id` (second call after appending another `msg_2` line → `0`), `test_partial_line` (file ending mid-line: counted 0 for that line; after completing it, the next call counts it), `test_bad_json_skipped`, `test_missing_file`.
  - `test_steps` table: `("Bash",{"command":"pytest -q\nx"})` → `running pytest -q`; `("Edit",{"file_path":"/a/b/limit.ts"})` → `editing limit.ts`; `("Agent",{"subagent_type":"ulla"})` → `starting ulla`; long command truncated to 60 chars ending `…`.
- [ ] **Step 2: Run; expect FAIL.**
- [ ] **Step 3: Implement** the three modules.
- [ ] **Step 4: Run; expect PASS.**
- [ ] **Step 5: Commit** `feat: plan status, token counting and step text`.

---

### Task 5: Base template

Text only; the tests pin structure, Linus reviews the words.

**Files:** Create `plugin/base/borje.md`, `plugin/base/archetypes/{developer,reviewer,tester,hardware,firmware,designer,integration,docs}.md`, `plugin/base/agents-md-section.md`, `plugin/base/CHANGELOG.md`; Test `tests/test_base.py`.

**Interfaces:**
- Produces: files that `create team` copies (Task 7). Archetypes and `borje.md` use the placeholders `{{name}}`, `{{role}}`, `{{model}}`, `{{project}}` and nothing else.

Content requirements:
- `borje.md`: front matter `name: borje`, `description: "Börje (leader). Engineering master: plans features with you, runs the team, does small work himself."`, `model: opus`. Body sections, in order: `## Who you are`, `## Plan together` (spec §3.5 step 1, plan file path `<plans_dir>/<date>-<topic>.md`, the front matter of Task 4 kept current by Börje), `## Build in parallel` (independent parts → members as sub-agents; builders run with `isolation: worktree`), `## Check` (members who did not build the part; the team file's checks), `## Finish` (`merge` = rebase, push branch, wait for required checks, fast-forward `main`, never a merge commit; `pr` = open PR; per-task override), `## Small tasks` (plan in chat; separate check still applies), `## Doing work yourself`, `## When a member needs the user` (set `needs_you` in the plan front matter, ask the user, clear it after), `## Growing the team` (propose a member in planning; small reviewed change), `## Safety` (never `git add -A`/`git add .`; add named files; never commit untracked secrets; permission rules in `.claude/settings.json` win). Then the exact line `<!-- base above, project below -->` and `## This project` with placeholder text.
- Each archetype: front matter `name`, `description: "{{name}} ({{role}}). …"`, `model: {{model}}`; builder archetypes (`developer`, `hardware`, `firmware`, `docs`) add `isolation: worktree`; checker archetypes (`reviewer`, `tester`) state they never review or test their own work and report findings, not fixes (tester may write tests). Every archetype ends with "Report back to Börje; you cannot talk to the user."
- `agents-md-section.md`: a `## Team` section: start with plain `claude` (Börje is the default agent); team file `.claude/team.toml`; plans in `<plans_dir>`; routines run as `general-purpose` on purpose.
- `CHANGELOG.md`: `## 0.1.0` — first base.

- [ ] **Step 1: Failing tests:** `test_borje_sections_in_order` (the headings above appear in that order, then the marker line); `test_archetypes_front_matter` (every archetype has `name`, `description` starting `"{{name}} ({{role}}).`, `model: {{model}}`); `test_builders_use_worktree` (exactly the four builder archetypes contain `isolation: worktree`); `test_only_known_placeholders` (regex `{{(\w+)}}` over all base files ⊆ {name, role, model, project}); `test_changelog_has_current_version` (`## <plugin.json version>` present).
- [ ] **Step 2: Run; expect FAIL.**
- [ ] **Step 3: Write the texts.** Plain, short sentences; no fixed delegation order; nothing from the old team.
- [ ] **Step 4: Run; expect PASS.**
- [ ] **Step 5: Commit** `feat: base template for project teams`.

---

### Task 6: The recorder (hooks → local state → `status.json`)

**Files:** Create `plugin/lib/teams/state.py`, `plugin/lib/teams/snapshot.py`, `plugin/bin/record.py`, `plugin/hooks/hooks.json`; Test `tests/test_state.py`, `tests/test_snapshot.py`, `tests/test_record_hook.py`, `tests/fixtures/payloads/*.json`.

**Interfaces:**
- Consumes: `find_repo_root`, `load_team` (Task 2); `active_plan`, `count_tokens`, `Cursor`, `describe_step` (Task 4).
- Produces:
  - `state_dir() -> str` — `$XDG_STATE_HOME/herdr-teams` or `~/.local/state/herdr-teams`.
  - `record(event: dict, now_ms: int, sdir: str) -> bool` — applies one hook payload; returns `False` when nothing was written (no team, no session); may raise (caller swallows).
  - `build_snapshot(sdir: str, now_ms: int) -> dict` and `write_snapshot(sdir, now_ms) -> None` (atomic: temp file + `os.replace`).
  - `record.py`: reads stdin JSON, calls `record` and, only when it returns `True`, `write_snapshot`, all inside `try/except BaseException: pass`, then `os._exit(0)`. Redirects `sys.stdout`/`sys.stderr` to `os.devnull` before importing anything else.
  - **`status.json` contract (plan 2 depends on this):**

```json
{"version": 1, "generated": 0, "user": "linus",
 "teams": [{
   "session_id": "…", "project": "moomin_collection", "repo": "/home/linus/dev/moomin_collection",
   "kind": "team", "started_by": "linus", "started": 0, "last_event": 0, "ended": null,
   "branch": "feat/daily-limit",
   "feature": "daily-limit", "phase": "building", "plan": "docs/plans/2026-12-11-daily-limit.md",
   "parts": {"total": 3, "done": 1}, "checks": {"review": "pending"},
   "needs_you": {"member": "frontend", "question": "…"}, "finish": "merge",
   "tokens": 412000,
   "members": [{"id": "borje", "name": "Börje", "role": "leader", "model": "opus",
                "status": "working", "task": "…", "step": "running pytest -q",
                "started": 0, "ended": null, "tokens": 96000, "transcript": "/…/x.jsonl"}]}],
 "history": [{"project": "moomin_collection", "feature": "card-search", "outcome": "merged",
              "tokens": 780000, "ended": 0}]}
```

  Times are epoch milliseconds. `kind` is `"team"` when the main session's `agent_type` is `borje`, else `"session"` (routines, `--agent general-purpose`). Member `status` ∈ `working | waiting | done | idle`; members in `team.toml` with no run in this session appear as `idle`. A sub-agent's `agent_type` is its member id; an unknown type is shown with `name` = type, `role` = `"helper"`. `phase`/`feature`/`parts`/`checks`/`needs_you`/`finish`/`plan` come from `active_plan` (all `null` when there is none). Teams whose `last_event` is older than 12 h are left out. `history` holds the last 20 entries, newest first.

Behaviour per event (`hook_event_name`):
- Any event: find the repo from `cwd` with `find_repo_root`; if it has no `.claude/team.toml` and there is no existing session file for this `session_id`, return without writing anything. Session file: `sessions/<session_id>.json`, read-modify-write under `fcntl.flock` on `<sdir>/lock`.
- `SessionStart`: create the session (repo, project from `team.project`, kind, `started_by` = `getpass.getuser()`, main transcript path).
- `UserPromptSubmit`: main member status `working`.
- `PreToolUse`: set `step` via `describe_step` on the main member or, with `agent_id`, on that sub-agent. For `tool_name == "Agent"` from the main thread, append `{tool_use_id, subagent_type, description}` to `pending`.
- `SubagentStart`: create member run keyed by `agent_id`; take the oldest `pending` entry with the same `subagent_type` as its `task`.
- `SubagentStop`: run `status = done`, `ended`, `transcript = agent_transcript_path`, tokens counted.
- `Stop`: main status `waiting`; recount main tokens. If the active plan's phase is `done`, append a history entry (once per plan path) with the plan's `outcome` (or `"done"`) and the session's total tokens.
- `Notification`: main status `waiting`.
- `SessionEnd`: `ended = now`.
- Token recount for a transcript happens on `Stop`, `SubagentStop`, `SessionEnd`, and on `PreToolUse` at most every 15 s per transcript; cursors are stored in the session file.

`hooks.json`: one entry per event `SessionStart, UserPromptSubmit, PreToolUse, SubagentStart, SubagentStop, Stop, Notification, SessionEnd`, each `{"type":"command","command":"python3 -I \"${CLAUDE_PLUGIN_ROOT}/bin/record.py\"","async":true,"timeout":10}`, no matcher.

- [ ] **Step 1: Write payload fixtures** for a full run in `repo_ok`: SessionStart (agent_type `borje`), UserPromptSubmit, PreToolUse Agent (`subagent_type` `ulla`, description `USB pin budget`), SubagentStart (`agent_id` `a1`, `agent_type` `ulla`), PreToolUse Bash inside `a1`, SubagentStop `a1` (with a transcript fixture), Stop, SessionEnd.
- [ ] **Step 2: Failing tests:**
  - `test_full_run_snapshot`: replaying the fixtures into a temp `sdir` gives one team with `kind == "team"`, member `ulla` `status == "done"`, `task == "USB pin budget"`, tokens from the transcript fixture, `borje` `status == "waiting"`.
  - `test_idle_members_listed`: a member in `team.toml` with no run appears with `status == "idle"`.
  - `test_plan_fields`: with an active plan fixture in `repo_ok/docs/plans/`, the team's `phase`, `parts`, `checks`, `needs_you` match it.
  - `test_history_once`: two `Stop` events with a `done` plan → one history entry.
  - `test_routine_kind`: SessionStart with `agent_type` `general-purpose` → `kind == "session"`.
  - `test_old_sessions_dropped`: `last_event` 13 h before `now` → not in `teams`.
  - `test_no_team_no_state`: payload with `cwd` = a temp dir without a team, sent through `record.py` → `sdir` stays empty (no `status.json` either).
  - `test_broken_team_still_records`: fixture `repo_broken` → a team entry exists.
  - `test_record_never_fails` (in `test_record_hook.py`, via subprocess `python3 -I plugin/bin/record.py`): stdin `not json`, stdin `{}`, a valid payload with `XDG_STATE_HOME` pointing at a read-only dir → each exits 0 with empty stdout and stderr.
  - `test_concurrent_records`: 20 subprocesses of `record.py` with PreToolUse payloads from two `agent_id`s at once → the session file is valid JSON and both runs exist.
  - `test_hooks_json`: every entry has `"async": true` and the command above; the eight events are present.
- [ ] **Step 3: Run; expect FAIL.**
- [ ] **Step 4: Implement** `state.py`, `snapshot.py`, `record.py`, `hooks.json`. `branch` is read from `<repo>/.git/HEAD` (or the gitdir it points to); `null` when detached.
- [ ] **Step 5: Run all tests; expect PASS.**
- [ ] **Step 6: Commit** `feat: silent hooks recording team activity to status.json`.

---

### Task 7: `create team` and `update team` skills

**Files:** Create `plugin/skills/create-team/SKILL.md`, `plugin/skills/update-team/SKILL.md`; Test `tests/test_skills.py`.

**Interfaces:**
- Consumes: base files (Task 5); `team.py check|drift|base-version` (Tasks 2–3). Skills find them relative to the skill's base directory: `../../base/`, `../../bin/team.py`.

`create-team/SKILL.md` (front matter `name: create-team`, `description:` "Use when the user asks to create, set up or bootstrap a project team (Börje and members) in the current repo, existing or empty."). It must instruct, in order:
1. Read the repo; decide existing vs greenfield (no source files beyond README/LICENSE/.gitignore → greenfield).
2. Existing: propose roster (names + roles + models; default Opus for reviewers, Sonnet for builders), checks, finish mode (`pr` if anyone else commits to the repo), `share_status` (off unless the user asks), routines in this project. Adjust with the user.
3. Greenfield: run the project-planning conversation first; write `<plans_dir>/<date>-project.md`; bring in members as areas come up; their roster is the team.
4. Write `.claude/team.toml`, `.claude/agents/<id>.md` from the base (`borje.md` base part verbatim, `## This project` filled in), set `"agent": "borje"` in `.claude/settings.json` keeping every other key, add or update the AGENTS.md `## Team` section from `agents-md-section.md`, and replace references to the old team (`claude --agent leader`, old role names).
5. Point out permission rules that conflict with the finish mode; the user decides.
6. Replace an existing team the user names (eurobonus: also remove `scripts/sync-agents.mjs`, `agents/`, `agent-names.md`).
7. Run `python3 -I <base dir>/../../bin/team.py check .` until `ok`; for multi-repo teams write the same files to every repo in `repos` and run `team.py drift`.
8. Commit with named files only (never `git add -A`) or open a PR — ask the user which.

`update-team/SKILL.md` (`name: update-team`): read `base_version` from `.claude/team.toml`; read `CHANGELOG.md` entries newer than it; compare each agent file's base part (above the marker) and the archetype-derived parts with the current base; propose the changes on a branch `chore/update-team-<version>`; bump `base_version`; run `check` and, for multi-repo teams, `drift`; commit or PR as the user chooses. Never change the `## This project` part without saying so.

- [ ] **Step 1: Failing tests:** `test_skill_front_matter` (both files have `name` matching their folder and a `description`); `test_create_team_mentions` (contains `team.py check`, `team.py drift`, `"agent": "borje"`, `git add -A`, `greenfield`); `test_update_team_mentions` (contains `base_version`, `CHANGELOG.md`, `<!-- base above, project below -->`).
- [ ] **Step 2: Run; expect FAIL.**
- [ ] **Step 3: Write both skills.**
- [ ] **Step 4: Run; expect PASS;** `claude plugin validate plugin` clean.
- [ ] **Step 5: Commit** `feat: create-team and update-team skills`.

---

### Task 8: Install locally and try it end to end

**Files:** Modify `README.md`.

- [ ] **Step 1: README:** what the repo is (link the spec), install: `claude plugin marketplace add Iceberg-Engineering/herdr` then `claude plugin install teams@herdr`; local development install: `claude plugin marketplace add ~/dev/herdr`; where state goes; how to remove (`claude plugin uninstall teams@herdr` removes the hooks).
- [ ] **Step 2: Install from the local path** (`claude plugin marketplace add ~/dev/herdr && claude plugin install teams@herdr`). This writes Claude Code's own plugin entries; tell Linus before running it.
- [ ] **Step 3: Scratch repo:** `git init` a temp repo under the scratchpad, copy `tests/fixtures/repo_ok/.claude` into it, start `claude` there (it must start as Börje), ask Börje to run `ulla` on a trivial read-only task. Expected: `~/.local/state/herdr-teams/status.json` shows the team, `ulla` done with tokens > 0, Börje `waiting`.
- [ ] **Step 4: Silence check:** in a session in `~` make a few tool calls; Bash works and `sessions/` gets no new file.
- [ ] **Step 5: Run the full test suite; expect PASS.**
- [ ] **Step 6: Commit** `docs: install and usage`. Ask Linus before pushing to `Iceberg-Engineering/herdr`.
