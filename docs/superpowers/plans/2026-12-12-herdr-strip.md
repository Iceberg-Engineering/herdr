# Herdr strip — Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** A Herdr mod `team` that shows every running agent team in a strip across the top of a new layout `team`, with a detail panel per project, a live feed per member, and Kristofer's disc golf team shared through the repo (spec §3.7, §3.8).

**Architecture:** The mod's source lives in this repo under `strip/` and an installer copies it to `~/.config/herdr-app/mods/team/` and writes `layouts/team.json` (a copy of `main.json` with one strip block). The mod only reads: `~/.local/state/herdr-teams/status.json` (written by the plugin's recorder) and `remote/*.json` (written by the strip's helper). All logic that decides what to show lives in a pure module `model.js` (no Herdr imports) tested with `node --test`; `main.js` only draws the view model. A small Python helper shipped with the mod does the two things that need git or transcripts: `share` (push our status to a hidden ref, fetch others') and `feed` (last lines of a member's activity).

**Tech Stack:** Herdr 0.1.21 mods (gpui-kit JavaScript, `herdr-app check --print-spec`), Node 24 (`node --test`, pure logic only), Python ≥ 3.11 stdlib (installer, helper, unittest), git plumbing for hidden refs.

**Spec:** `docs/superpowers/specs/2026-12-11-project-teams-design.md` §3.7 (strip), §3.8 (shared status), §5 (lessons), §6 (left to the builder). Mockups: `docs/superpowers/mockups/combination.html` option 2, `project-detail.html`. Herdr facts with sources: `.superpowers/research/herdr-mod-facts.md` (controller copies excerpts into briefs).

## Global Constraints

- Layout `team` is a copy of the current `main` (0.1.21) with one block `{"id": "team", "type": "block", "size": {"px": 104}, "min": 60, "max": 420, "content": {"mod": "team"}}` inserted in the `work` column directly after `tabs`. `main.json` and every shipped layout/mod are never written.
- `mods/team/mod.json` is `{"place": "none", "title": "Team"}` (so the folder never docks itself into `main`).
- The mod never writes outside `~/.local/state/herdr-teams/` (and only through the helper); it never blocks: every `exec` has a timeout ≤ 20 s and runs in `cx.spawn`; a missing or half-written file keeps the last good view.
- `init` returns early when `checking()` is true, except for fixture mode (props carrying `status`, Task 3), which renders that data without timers, exec or file reads.
- Colours come from `theme()`: amber = `theme().blocked` (needs you), red = `theme().ansi1` (failed), working = `theme().working`, idle/dim = `theme().dim`. No hard-coded hex.
- Strip: one column per team; full columns for teams that need the user or whose `repo` is a prefix of any live pane `cwd` in the shown space; others narrow (phase bar, status dot, tokens). Idle members hidden in the strip, shown in the detail.
- Phase bar has four parts: plan → build → check → done (`planning`, `building`, `checking`, `done`); `stopped` shows red-outlined; `null` shows empty.
- Tokens: `null` shows `–`; numbers as `812`, `12.4k`, `1.2M`. Times as `45s`, `12m`, `3h 05m`.
- Shared status contains only: project, feature, phase, parts, checks, needs_you, finish, tokens, started, last_event, started_by, and members' id/name/role/status/task/started/tokens. Never prompts, steps, transcripts, paths, branch names.
- Hidden ref: `refs/team-status/<github-login>`, one commit replacing the previous (force push), only for teams whose `team/team.toml` has `share_status = true`, pushed at most every 30 s while the team is active and at once when `needs_you` changes; others' refs fetched about every 30 s; a remote status older than 10 minutes is not shown.
- Python ≥ 3.11 stdlib only; one test command for everything: `python3 -m unittest discover -s tests -t .` (it runs the node tests too when `node` is on PATH, skipping them otherwise).
- Installing into `~/.config/herdr-app` or switching Herdr's layout needs Linus's OK (it changes his running app).

## Review Focus

1. `status.json` missing, empty, or half-written mid-read → the strip shows "No teams running" or keeps the last good view; never an error card. (Task 2 `test_bad_status_inputs`, Task 4 `test_half_written_keeps_last_good`.)
2. Ten teams in a narrow window → narrow columns wrap into one scrolling row; no text overlaps; full columns never squeeze below 220 px. (Task 2 `test_many_teams_layout`.)
3. A Copilot team (tokens per member, `transcript: null`) and a member with `runner: "codex"` (tokens `null`) → shown with `–`, feed says "No live feed for this member". (Task 2 `test_null_tokens_and_runner`, Task 6 `test_feed_without_transcript`.)
4. Offline or no push rights → `share` times out or fails; the strip keeps working and shows the remote column as stale, never blocks or spams errors. (Task 7 `test_share_offline`, `test_share_no_rights`.)
5. Herdr zoom ≠ 1 and window resize → column widths follow `on_size_change`; verified by screenshot at zoom 1 and 1.25 in Task 8.

---

### Task 1: Mod skeleton and installer

**Files:** Create `strip/mod/main.js`, `strip/mod/model.js`, `strip/mod/mod.json`, `strip/install.py`, `strip/fixtures/` (empty for now), `tests/test_strip_install.py`, `tests/test_strip_node.py` (runs `node --test strip/test/`), `strip/test/model.test.mjs`.

**Interfaces:**
- `python3 strip/install.py [--herdr DIR] [--dry-run]` (default DIR `~/.config/herdr-app`): copies `strip/mod/*` to `DIR/mods/team/` (overwrites only that folder), and writes `DIR/layouts/team.json` = `DIR/layouts/main.json` with the strip block inserted after the node with `"id": "tabs"` inside the node `"id": "work"`, plus `"cloned_from": {"name": "main", "version": <main's version>}`. Refuses (exit 1, message) if `main.json` has no `work`/`tabs` nodes or if `team.json` exists and was not written by the installer (marker key `"installed_by": "herdr-teams"`). Never writes `main.json`, `shared.json`, `.state/`. Prints what it did; `--dry-run` writes nothing.
- `main.js` default-exports `class Team extends View` rendering "No teams running" in a `v_flex().id("team-root")`.
- `model.js` exports nothing yet but loads under node (`export {}`), and has no `gpui-kit`/`herdr` imports (a test asserts this).

- [ ] **Step 1: Failing tests:** `test_install_writes_mod_and_layout` (temp DIR with a copy of a fixture `main.json` built from the real 0.1.21 structure: `team.json` has the block right after `tabs`, `main.json` byte-identical afterwards); `test_refuses_foreign_team_layout`; `test_refuses_unknown_main_structure`; `test_dry_run_writes_nothing`; `test_model_has_no_herdr_imports`; `test_herdr_check_passes` (skipped if `herdr-app` absent: copy `strip/mod` to a temp dir and run `herdr-app check <tmp>`; exit 0).
- [ ] **Step 2–4:** red, implement, green.
- [ ] **Step 5: Commit** `feat: strip mod skeleton and installer`.

### Task 2: View model (`model.js`)

**Files:** Modify `strip/mod/model.js`; Test `strip/test/model.test.mjs`; fixtures `strip/fixtures/{one-team,many,copilot,needs-you,half,empty}.json` (status.json shape from `plugin/lib/teams/snapshot.py`).

**Interfaces:**
- `export function buildView(status, remote, here, now, width) -> View` where `status` is the parsed status.json or `null`; `remote` is a list of `{login, status}` (Task 7 shape: one team each); `here` is `{folders: string[]}` (live pane folders of the shown space); `now` ms; `width` px of the strip.
- `View = {empty: bool, columns: Column[], overflow: bool}`; `Column = {key, project, owner (login or null), wide: bool, phase: 0..4 | "stopped" | null, needsYou: {member, question} | null, failed: bool, feature, checks: [{name, ok}], tokens: string, time: string, rows: Row[], x, w}`; `Row = {name, role, text (task or step), time, tokens, state: "working"|"waiting"|"needs"|"failed"}`.
- Helpers exported for tests: `fmtTokens(n)`, `fmtTime(ms)`, `phaseIndex(phase)`, `isHere(repo, folders)`, `layoutColumns(columns, width)` (wide ≥ 220 px, narrow 120 px, gap 8; wide columns first in last_event order; narrow ones fill the rest; `overflow` when they don't fit).
- `failed` = any check false, or phase `stopped`, or a member status `failed`.

- [ ] **Step 1: Failing tests:** `test_fmt` (812 → "812", 12400 → "12.4k", 1234567 → "1.2M", null → "–"; 45 000 ms → "45s", 720 000 → "12m", 11 100 000 → "3h 05m"); `test_phase_index`; `test_is_here` (prefix on path boundary: `/a/b` is here for `/a/b/c`, not for `/a/bc`); `test_wide_rules` (needs-you → wide; repo here → wide; else narrow); `test_idle_hidden`; `test_failed_and_amber`; `test_remote_marked_and_stale_dropped` (owner set; older than 10 min dropped); `test_many_teams_layout` (10 teams at 900 px: no overlap, wide ≥ 220, overflow true); `test_null_tokens_and_runner`; `test_bad_status_inputs` (null, `{}`, `{"teams": "x"}`, teams with missing keys → `empty: true` or partial columns, never throws).
- [ ] **Step 2–4:** red, implement, green (`node --test strip/test/` and the python wrapper).
- [ ] **Step 5: Commit** `feat: strip view model`.

### Task 3: Draw the strip

**Files:** Modify `strip/mod/main.js`; Test `tests/test_strip_render.py` (skipped without `herdr-app`).

**Interfaces:** `render` draws `buildView(...)`: per column a header (project, `· <owner>` for remote, phase bar of 4 segments, time, tokens), the feature line with checks (`review ✓ tests ✗`), and for wide columns one row per non-idle member (`Name (role)  text  time  tokens`, truncated). Amber left border when `needsYou`, red when `failed`. Each column has `.id("col-" + key)` and is clickable (opens the detail in Task 5; for now sets `this.sel`). `on_size_change` on the root stores the width (divide by `settings().zoom` only if Task 8's screenshot shows it is needed — keep one helper `pxFromSize`).
Fixture mode: when `init` receives props `{"status": {...}, "here": [...], "now": <ms>, "width": <px>, "sel": <key or null>}`, it renders that data directly (no timers, no exec, no file reads), even while `checking()`. `herdr-app check` cannot run async work, so this is how render tests see real data. The tests build a temp mod folder containing copies of the real files plus a `main.js` wrapper that imports the real view and passes fixed props: `import Real from "./team.js"; export default class extends Real { init(_p, cx) { super.init(FIXTURE, cx) } }` (the real `main.js` copied as `team.js`). If that import does not work under check, the implementer records why in the report and uses the closest working alternative.

- [ ] **Step 1: Failing tests:** `test_render_one_team` (`--print-spec` of the wrapper with `one-team.json` contains the project name, `review ✓`, the member name and role, and 4 phase segments); `test_render_needs_you_amber` (spec contains the `blocked` theme colour value on the column border); `test_render_empty` ("No teams running").
- [ ] **Step 2–4:** red, implement, green.
- [ ] **Step 5: Commit** `feat: draw the strip`.

### Task 4: Live data

**Files:** Modify `strip/mod/main.js`; Test `tests/test_strip_render.py` (fixture `half.json`).

**Interfaces:** in `init` (not checking): state dir `${home()}/.local/state/herdr-teams`; load `status.json` and `remote/*.json` with `readTextFile`/`fs.readdir` in `cx.spawn`; re-load on `watchFolder(stateDir)` (create nothing; if the folder is missing or `watchFolder` throws, fall back to the timer) and on `cx.timer.every(10000)` while `window()?.visible !== false`; keep the last good parse when JSON fails; `here` from `panes()` of the shown space (`focused()?.space ?? spaces().find(s => s.active)?.id`, panes whose `tab` belongs to that space's `tabs`); `now` from `Date.now()` each render, with a 1 s timer only while any member is working (for the clock).

- [ ] **Step 1: Failing tests:** `test_half_written_keeps_last_good` (pure function `parseStatus(text, lastGood)` in model.js — node test); `test_here_folders` (pure `hereFolders(spaces, panes, focused)` in model.js with recorded Herdr shapes from the facts file).
- [ ] **Step 2–4:** red, implement, green.
- [ ] **Step 5: Commit** `feat: strip reads live state`.

### Task 5: Detail panel

**Files:** Modify `strip/mod/main.js`, `strip/mod/model.js`; Test `strip/test/model.test.mjs`, `tests/test_strip_render.py`.

**Interfaces:** `buildDetail(team, history, now) -> Detail` in model.js: header (phase labels, started_by, started time, total time, tokens), `members` (all, idle included: name, role, model or "–", status, task or what it waits for, time, tokens; the needs-you member shows its question), `feature` (plan path, parts `done/total`, branch, finish, checks), `recent` (history entries for this project: feature, outcome, tokens). Clicking a column sets `this.sel = key`, calls `this.h.focus()`; the strip block shows the detail in place (view swap, as the old mod did), with a `← all projects` button top left (`.id("back")`); `escape` on `on_key_down` closes it; the panel scrolls (`overflow_y_scrollbar`). Clicking the plan path opens it with `exec("xdg-open", [abs path])`. Worktrees: `exec("git", ["worktree", "list", "--porcelain"], {cwd: repo, timeout: 5000})` once when the panel opens, shown as a list of paths relative to the repo's parent.

- [ ] **Step 1: Failing tests:** `test_detail_members_include_idle`; `test_detail_needs_you_question`; `test_detail_recent_filters_project`; `test_render_detail_back_button` (print-spec contains `back` id and "← all projects").
- [ ] **Step 2–4:** red, implement, green.
- [ ] **Step 5: Commit** `feat: strip detail panel`.

### Task 6: Live feed per member

**Files:** Create `strip/mod/helper.py` (`feed` command); Modify `strip/mod/main.js`, `strip/mod/model.js`; Tests `tests/test_strip_helper.py`, node tests.

**Interfaces:**
- `python3 -I helper.py feed <transcript-path> [--lines 40]` prints JSON `[{t, kind: "read"|"edit"|"run"|"output"|"say", text}]` for the last N tool uses/results/assistant texts of a Claude transcript (reads at most the last 1 MiB; each `text` ≤ 200 chars; never prints thinking blocks or user prompts); missing/unreadable file → `[]`, exit 0.
- Clicking a member row in the detail opens a feed view (back returns to the detail) that runs the helper every 3 s while shown; member without a transcript → "No live feed for this member".
- The installer copies `helper.py` with the mod.

- [ ] **Step 1: Failing tests:** `test_feed_kinds` (transcript fixture with Read, Edit, Bash + result, text, thinking, user prompt → only allowed kinds, no thinking/prompt text); `test_feed_tail_only` (3 MiB transcript → reads ≤ 1 MiB); `test_feed_without_transcript` (`[]`); node `test_feed_view_model`.
- [ ] **Step 2–4:** red, implement, green.
- [ ] **Step 5: Commit** `feat: live feed per member`.

### Task 7: Shared status through the repo

**Files:** Modify `strip/mod/helper.py` (`share` command); Modify `strip/mod/main.js`; Tests `tests/test_strip_share.py`.

**Interfaces:**
- `python3 -I helper.py share [--state DIR]`: for each team in `status.json` whose repo's `team/team.toml` has `share_status = true` (read with tomllib; for multi-repo teams the ref goes to the remote of the repo named by the first entry of `repos` that has an `origin`): build the shared JSON (Global Constraints list only), and if it changed or 30 s passed since the last push and the team is active, push it as a parentless commit with one file `status.json` to `refs/team-status/<login>` with `git push --force origin <commit>:refs/team-status/<login>` (timeout 15 s); then `git fetch origin '+refs/team-status/*:refs/remotes/team-status/*'` (timeout 15 s) and write each other login's file to `DIR/remote/<project>--<login>.json` (atomic). `<login>` from `gh api user -q .login`, cached in `DIR/login` for a day; no `gh` → `git config user.email` local part. Never prints prompts; exits 0 on every error, writing the error to `DIR/share-error.txt` (one line).
- The mod runs `share` every 30 s in `cx.spawn` with `exec(..., {timeout: 20000})` only while some team has sharing on or remote files exist; a non-empty `share-error.txt` shows as a dim "sharing paused" note in the strip.

- [ ] **Step 1: Failing tests** (local bare repo as `origin`, two clones as Linus and Kristofer): `test_share_pushes_only_allowed_fields`; `test_share_skips_teams_without_opt_in`; `test_share_fetch_writes_remote`; `test_share_rate_limit` (two runs within 30 s, unchanged → one push); `test_share_needs_you_pushes_at_once`; `test_share_offline` (origin path missing → exit 0, error file, finishes < 20 s); `test_share_no_rights` (origin read-only dir → same); `test_ref_is_single_commit` (after 3 pushes the ref has no parent).
- [ ] **Step 2–4:** red, implement, green.
- [ ] **Step 5: Commit** `feat: share team status through hidden refs`.

### Task 8: Install, try in Herdr, docs

- [ ] **Step 1:** README section "Herdr strip": install (`python3 strip/install.py`), switch (`herdr-app do layout.switch '{"name":"team"}'`), back to main (`... '{"name":"main"}'` or `ctrl-alt-shift-escape`), uninstall (delete `mods/team` and `layouts/team.json`), sharing opt-in (`share_status = true` in `team/team.toml`), for Kristofer too.
- [ ] **Step 2 (needs Linus's OK):** run the installer for real; `herdr-app status` errors `[]`; switch to `team`.
- [ ] **Step 3:** with the scratch team repo from part 2 (`claude -p` as Börje with one sub-agent) take `herdr-app shot` screenshots: strip with one wide column; detail panel; feed; at zoom 1 and 1.25; fix width handling per the result (`pxFromSize`).
- [ ] **Step 4:** shared status try: a throwaway private repo (or a local bare remote) with `share_status = true`, two clones, confirm the other column appears marked with the login.
- [ ] **Step 5:** full suite green; commit `docs: Herdr strip install and use`; ask Linus before pushing.
