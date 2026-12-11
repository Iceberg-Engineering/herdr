# Project teams: design

Date: 2026-12-11. Status: approved by Linus, 2026-12-11; amendment 3.11 approved by Linus, 2026-12-11.
Owner: Linus (lisberg). Second user: Kristofer (disc golf).

## 1. Intent

Until 2026-12-11 one agent team was installed for the whole machine
(`~/.claude/team/`, `~/.claude/agents/`, a Herdr "party" mod with RPG art and
experience points). It was reset (see the backup and checklist in
`~/backups/agent-team-2026-12-11/`). Linus found it clunky: one fixed nine-role
team for every project, a fixed delegation order, a leader locked down by a
shell guard, and a lot of decoration.

The replacement:

- **A dedicated team per project**, committed in that project's repo, so
  everyone who clones the repo (Linus, Kristofer) gets the same team.
- **A shared base** that every team starts from and can later be updated
  against. The base holds no project knowledge; each project builds its own
  team from it, shaped by the work that project needs.
- **A minimal Herdr view** that shows what each team is doing, for how long, and
  how many tokens it has used, without any game layer.

Nothing from the old team's process or role set carries over, except the leader
name Börje and the lessons in section 5.

## 2. Goals, non-goals, anti-goals

Goals:

1. `create team` gives any project, existing or new, a team that fits it,
   agreed with the user, committed in the repo.
2. Feature work follows one default workflow: plan together, build in
   parallel, check by separate members, finish per the project's setting.
3. `update team` brings base improvements into a team as a reviewed change.
4. The Herdr strip shows every running team at a glance, with detail on click,
   including Kristofer's disc golf team.
5. Works the same for Linus and Kristofer.

Non-goals (for now):

- Teams sending work to other teams. Disc golf is one team across two repos;
  Fitness_meals ↔ Pumpa.win is an external integration handled inside the
  Fitness_meals team; RaidSage (wclogs_analyzer) ↔ wow_addons is not needed yet.
- Typing to a member directly or taking over a member's session (see 4.4).
- Token budgets or cost alerts. Tokens are shown, not limited.
- Sharing live status for projects other than disc golf.

Anti-goals (a failure even if it works):

- Any RPG mechanic: art, classes, levels, experience, bosses.
- A hook that can block a tool call (deny, or a non-zero exit that Claude Code
  treats as blocking). Hooks only record.
- Editing `~/.claude/settings.json` by hand (or by a script) to install or run
  a team. Installing the plugin through Claude Code's own plugin commands,
  which records it in that file, is fine (decision: Claude, 2026-12-11).
- A team that only works inside Herdr, or only on Linus's machine.
- Routines that silently change behaviour because a team was installed.
- A fixed, mandatory delegation pipeline that runs every role on every task.

## 3. Decisions

### 3.1 Where things live

| What | Where |
| --- | --- |
| Base (Claude Code plugin) | `Iceberg-Engineering/herdr` (internal), folder `plugin/` |
| Herdr layout and mod for the strip | same repo, folder `herdr/` |
| This design and later plans | same repo, `docs/superpowers/` |
| A project's team | that project's repo (section 3.3) |

The plugin is installed by Linus and Kristofer through Claude Code's plugin
marketplace mechanism, from this repo. The plugin's version is the base
version. Kristofer needs read access to this repo and write access to both
disc golf repos (for PR branches and his status ref). Linus will grant both;
it is a prerequisite, not part of the build. Kristofer runs Linux with Herdr,
Claude Code, `python3`, `git` and `gh` (the user, 2026-12-11), so both
machines are Linux with the same toolset: hooks and helpers may use `python3`.

### 3.2 The plugin

Provides:

- **`create team`** (a command/skill). See 3.4.
- **`update team`**: reads the project's team file for the base version it came
  from, compares the team with the current base, and proposes the changes as
  a normal commit/PR. Nothing changes without the user's review. For disc golf
  it also reports drift between the two repos' copies.
- **The base template**: Börje's instructions (the workflow in 3.5), a catalogue
  of member archetypes `create team` can draw from (e.g. developer, reviewer,
  tester, hardware, firmware, designer, integration, docs), the team file
  format, and the default models.
- **Hooks that feed the strip** (3.7). Registered by the plugin itself, so
  disabling or removing the plugin removes them. They never block and never
  exit non-zero on their own failure.

The plugin is installed per user (`/plugin`), never declared in a project's
committed settings; a public repo (wow_addons) and anyone without access to
`herdr` must work unchanged. **A team works fully without the plugin**: the
agent files, team file and Börje's instructions are self-contained and never
call plugin scripts. Without the plugin the team is only invisible in the
strip and `create team` / `update team` are unavailable. (Claude's call.)

### 3.3 A project's team, as committed in the repo

- `.claude/agents/<id>.md`: one Claude Code agent file per member, Börje
  included. Every member has a personal name and a role; the description
  shows both ("Ulla (hardware). …"). `<id>` is a lowercase ASCII form of the
  name.
- A team file (e.g. `.claude/team.md`, exact name left to the builder) holding:
  base version; roster (name, role, model, what the member does); the
  project's checks (commands, e.g. tests, ERC/DRC); finish mode (`merge` or
  `pr`); whether live status is shared (3.8); the routines in this project
  and that they run as `general-purpose` on purpose (3.9).
- `.claude/settings.json` in the repo sets Börje as the default agent, so a
  plain `claude` in that repo starts as Börje, for everyone who clones it.
  Other folders are unaffected.
- The project's `AGENTS.md` gets a short section on the team, and every
  reference to the old team (`claude --agent leader`, Börje/Ulf/Tore as the old
  roles, etc.) is replaced.
- Börje proposes names, roles and models during `create team`; the user
  approves. Default models: Opus for Börje and reviewers, Sonnet for builders.

### 3.4 `create team`

Existing project:

1. Börje reads the repo (languages, hardware/software, tests, CI, docs,
   existing AGENTS.md and agent files).
2. Proposes a roster, checks, models and finish mode. The user adjusts.
3. On approval, writes the files of 3.3 as one commit or PR (per the user's
   choice at that moment).

Greenfield project (empty or near-empty repo):

1. Börje first runs a planning conversation for the whole project: what it is,
   for whom, main parts, what done looks like. Result: a project plan committed
   at `docs/plans/<date>-project.md`.
2. As the plan reaches an area that needs expertise (a board, a UI, an
   integration), Börje brings in a member for it, who helps shape that part.
3. The members who helped become the roster. Plan and team are approved and
   committed together.

Teams grow: when a feature needs expertise the team lacks, Börje proposes a new
member during that feature's planning; adding it is a small reviewed change.

### 3.5 Börje's workflow

Feature:

1. **Plan together.** Börje and the user write a detailed plan. Börje brings in
   the members the task needs. The plan is a committed file,
   `docs/plans/<date>-<topic>.md`. Nothing is built before the user approves.
2. **Build in parallel.** The plan is split into independent parts; each part
   goes to a member running as a Claude Code sub-agent in its own git worktree,
   in parallel where parts do not depend on each other.
3. **Check by separate members.** Review, tests and the project's other checks
   are done by members who did not build that part.
4. **Finish** per the project's finish mode, overridable per task by the user
   ("merge it when done" / "give me a PR"):
   - `merge`: rebase onto `main`, push the branch, wait for the required
     checks, then fast-forward `main` to that same commit. Never a merge
     commit. (The org ruleset on default branches requires status checks and
     linear history and forbids non-fast-forward pushes; pushing an unchecked
     commit straight to `main` would be rejected.)
   - `pr`: open a PR for the user (or Kristofer) to review and merge.
   Repos someone else also works in default to `pr` (disc golf).

Small tasks: the plan is a few lines in chat for the user to OK, not a file.
The separate check still applies.

Börje does small pieces of work himself where starting a member makes no
sense; that is guidance in his instructions, not enforced.

When a member needs the user, it reports to Börje, who asks the user; the
strip shows that member as "needs you".

Börje keeps a short status header at the top of the feature's plan file
(phase: planning / building / checking / done, plus parts and check results).
That is part of his normal work, not a plugin call; the plugin's hooks read
it to show the phase. For small tasks without a plan file the strip shows the
phase from activity alone. (Claude's call.)

Permission rules already committed in a project (e.g. eurobonus denies
`git push * main`) are kept; `create team` points out when they conflict with
the chosen finish mode, and the user decides there. (Claude's call.)

### 3.6 Disc golf

One team for the product, spanning `disc_golf` (hardware: KiCad, mechanics) and
`disc_golf_sw` (firmware, mobile app, webpage). The team files are committed in
both repos and kept identical; the team expects the other repo cloned next to
it (`../disc_golf`, `../disc_golf_sw`). Drift between the copies is flagged by
`update team` and by a small CI check in both repos. Finish mode `pr`. Live
status shared (3.8).

### 3.7 The Herdr strip

A new Herdr layout `team`, cloned from `main` (`main` stays untouched), with
one strip block across the top.

Strip (horizontal, ~5 lines at most):

- One column per project with a running team.
- Column header: project name, a 4-part phase bar plan → build → check →
  done, total time and tokens; under it the feature name and check results
  (`review ✓ tests ✗`).
- Full columns for projects that need the user and the project in the Herdr
  space being viewed: one row per working member with name, role, current
  task or step, time, tokens.
- Other projects shrink to a narrow header (phase bar, status, tokens). Click
  to open.
- Amber = needs you; red = something failed. Idle members hidden in the strip.
- Kristofer's disc golf team appears as its own column, marked with his name;
  in his strip, Linus's appears the same way.
- Routine runs appear like any other team.

Detail panel (click a project):

- A "← all projects" back button top left; Esc also closes.
- Header: phase bar with labels, who started the feature and when, total time
  and tokens.
- Team: all members including idle, with name, role, model, current task or
  what it waits for, time, tokens. A member that needs the user shows its
  question.
- This feature: link to the plan file, parts done/running/waiting, branch and
  worktrees, finish mode, each check's result.
- Recent features: outcome (merged, PR, stopped) and tokens.
- Clicking a member opens a read-only live feed of its activity (files read,
  edits, commands and output), from its transcript.

Data: the plugin's hooks record session, sub-agent and tool events (current
step per member, phase, needs-you) to local state; tokens are summed from
Claude Code's transcripts. The mod reads that state. Approved mockups
(HTML stand-ins for look and content, not code to port; the mod is
gpui-kit): `docs/superpowers/mockups/combination.html` option 2 ("quiet
projects shrink") and `docs/superpowers/mockups/project-detail.html` plus the
back button described above. `horizontal.html` shows the rejected
alternatives.

### 3.8 Shared live status (disc golf only, for now)

- Opt-in per project in the team file.
- Each person's machine writes a small JSON status (the strip's data for that
  project: feature, phase, member names/roles/tasks, times, tokens, needs-you;
  never prompts, code or transcripts) to its own hidden ref in the project's
  remote, `refs/team-status/<github-login>`, as a single commit replacing the
  previous one. Not a branch, no notifications, no history growth.
- Pushed only while a team is active, at most about every 30 s, plus at once
  on needs-you. The strip fetches the other refs about as often. Up to about a
  minute of delay is accepted.
- For disc golf, the ref lives in `disc_golf_sw`'s remote. The org ruleset
  targets only default branches, so these refs are not affected by it
  (checked 2026-12-11).

### 3.9 Routines

The five routines (`fm-sync`, `fm-triage`, `fm-reminder`, `moomin-sync`,
`moomin-feedback`) keep their prompts and tool limits. Each `run.sh` starts
`claude --agent general-purpose` explicitly, so a project's default agent never
changes a routine. The team file records this.

### 3.10 Rollout

Order (the user, 2026-12-11):

1. Change the five routines' `run.sh` to `--agent general-purpose` (3.9), before
   any team sets a default agent.
2. Build the plugin and the Herdr strip.
3. Pilot: `moomin_collection` (one repo, one person).
4. Then `disc_golf` + `disc_golf_sw`, then the rest one at a time.

First round, each through `create team` and the user's approval:

- `disc_golf` + `disc_golf_sw` (one team, 3.6)
- `moomin_collection`
- `Fitness_meals`
- `wow_addons` (public repo: the team files are public; nothing private about
  the user's setup goes in them)
- `wclogs_analyzer` (RaidSage; clone to `~/dev/wclogs_analyzer` first)
- `eurobonus_travel`: replace its existing six-role team and remove the
  generator `scripts/sync-agents.mjs` and its source `agents/` and
  `agent-names.md`, in the same PR.

The remaining project AGENTS.md references to the old team
(`wow_addons`, `Fitness_meals` incl. `docs/handoff/standing-rules.md`,
`moomin_collection`) are fixed as part of each project's `create team`.

### 3.11 Tool-agnostic teams (amendment, 2026-12-11)

Added by Linus after approval: teams must not be tied to Claude Code. Two
needs, both required:

1. **Members on another tool.** For example a second reviewer on Codex, for a
   different perspective, while Börje runs in Claude.
2. **The whole team in GitHub Copilot.** At work Linus only has Copilot, used
   as Copilot CLI inside Herdr. The work machine can install the base from
   `Iceberg-Engineering/herdr`, and the work repos may carry team files.

Decisions:

- **One neutral team definition per repo.** `.claude/team.toml` moves to
  `team/team.toml`; each member's instructions live in
  `team/members/<id>.md` (tool-neutral Markdown, base part above the marker,
  project part below). This is the source of truth.
- **Generated tool files, committed.** `create team` and `update team` write
  each supported tool's files from the definition: `.claude/agents/<id>.md`
  (Claude Code) and `.github/agents/<id>.agent.md` (Copilot CLI, also used
  by VS Code chat and Copilot's cloud agent). A `generate` command does this
  deterministically, so it can run without the plugin's skills, and `check`
  fails when generated files are out of step with the definition. Claude's
  default agent stays `.claude/settings.json` `"agent": "borje"`; Copilot's
  start is `copilot --agent borje` (or Copilot's repo-level default, if it
  has one), written in AGENTS.md.
- **Runner per member.** `runner = "host"` (default): a sub-agent of the tool
  Börje runs in. `runner = "codex" | "claude" | "copilot" | "antigravity"`: Börje starts it
  from the shell in non-interactive mode (`codex exec`, `claude -p --agent
  <id>`, `copilot --agent <id> --prompt`), read-only for checkers, in its own
  worktree with write access for builders. The member's brief is the same
  text either way; the instruction file is passed or generated for that tool.
  Amendment 2026-12-11: `antigravity` (Google's `agy` CLI) is also a member runner (members only; it does not host teams). It replaced `gemini`, whose CLI Google no longer supports for coding.
- **The base ships as two plugins** from the same `herdr` repo, sharing code
  and texts: a Claude Code plugin and a Copilot CLI plugin. Both provide
  `create team` / `update team` and the recorder hooks.
- **The strip covers both hosts.** The recorder gets a Copilot adapter (Copilot
  CLI hooks: same JSON shape family as Claude Code's, loaded from plugins or
  `.github/hooks/`). `status.json` stays the single contract and gains a
  `tool` per team and a `runner` per member. Members run through another
  tool's CLI show as Börje's shell step while they run; their tokens are read
  from that tool's own session log where it has one, else shown as unknown.
  Amendment 2026-12-12: Copilot-hosted teams count tokens too. The recorder
  reads Copilot CLI's session log
  (`$COPILOT_HOME`/`~/.copilot` `session-state/<session_id>/events.jsonl`,
  `session.usage_record` events, input minus cache reads plus output, the
  same rule as Claude); usage without `agentId` is Börje's, sub-agent usage
  goes to the member by agent id, or by the `subagent.started` agent name.
  Copilot members still have no transcript path.
- **Copilot hooks run synchronously and can block.** The recorder must stay
  fast under Copilot: bounded lock wait (give up after about 2 s), bounded
  transcript reads per call, never exit 2, never print a decision.

## 4. Approaches considered

### 4.1 Per-project vs shared team

Chosen: per-project teams from a shared base. The old single machine-wide team
did not fit projects as different as a PCB and a web app.

### 4.2 How teams relate to the base over time

- Copy once, project owns it: drifts, improvements never arrive.
- Generated from base + project settings: needs the base to use or regenerate a
  team.
- **Chosen: copy once, record the base version, `update team` proposes
  changes as a reviewed PR.** Nobody needs the base to use a team.

### 4.3 Where the base lives

- Local folder: only Linus could create/update teams.
- Plain git repo with scripts.
- **Chosen: a Claude Code plugin in `Iceberg-Engineering/herdr`**: installable
  by both users, versioned, ships its own hooks.

### 4.4 How members run

- **Chosen: Claude Code sub-agents only**, each in its own worktree. One way
  of working everywhere; visibility comes from the strip, Börje's session and
  the read-only activity feed. Cost: no typing to a member directly.
- Herdr terminals with sub-agent fallback: two paths, part of what made the
  old team clunky.
- Herdr terminals only: no team without Herdr.

### 4.5 Disc golf across two repos

- **Chosen: team in both repos, identical, drift check.**
- One repo only: no team when opening the other.
- Umbrella repo: a third repo to clone and keep current.

### 4.6 Shared live status

- Herdr `hc machine`: SSH access to each other's machine. Rejected.
- Cloudflare Worker / Supabase: a new service.
- **Chosen: through the repo**, hidden per-person refs.

### 4.7 Routines

- **Chosen: routines name `--agent general-purpose` explicitly.**
- Run as Börje: heavier, mixes untrusted input with a leader that starts
  agents.

### 4.8 Tool-agnostic teams

- Separate hand-written teams per tool: they would drift apart at once.
- One tool's files as the source, converted for the others: ties the format
  to one vendor's quirks.
- **Chosen: a neutral definition with generated, committed tool files**, and
  a runner per member for cross-tool members.

## 5. Constraints and lessons

- A hook whose file is missing makes `python3` exit 2; a `PreToolUse` hook
  exiting 2 blocks every Bash call in sessions that still have it registered.
  Hence: hooks ship inside the plugin, never block, and fail silent.
- Whether running sessions reload hook changes is unconfirmed: treat any hook
  change as needing a session restart.
- Routines depended silently on the default agent. Hence 3.9.
- Herdr's layout plus `shared.json` is the switch for a mod: the strip only runs
  in the `team` layout.
- Herdr mods are gpui-kit JavaScript (no HTML/CSS/DOM); they can `exec`
  programs and fetch URLs; `herdr-app check <mod>` must pass and the mod must be
  tried in the app.
- Herdr's own layouts and mods are read-only; clone before editing.
- An untracked `fm-dumps-staging.key` sits in `~/dev/disc_golf`; agents must not
  `git add -A` blindly (the disc golf team file should name it, and it should
  be ignored or moved; ask Linus).

## 6. Left to the builder

- Exact file names (team file, command names, mod folder), JSON formats of
  local state and shared status, hook event mapping to phases.
- How the plugin marketplace entry is set up for an internal repo.
- How the mod gets data (reading files vs `exec` of a small helper), polling
  intervals within the limits above.
- The CI drift check's form for disc golf.
- Member archetype texts in the base, within section 3.5.
