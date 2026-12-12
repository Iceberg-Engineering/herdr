# herdr

Plugin marketplace for Claude Code and GitHub Copilot CLI. Plugin `teams`: per-project agent teams led by Börje.

## Requirements

- `python3` 3.11 or newer (hooks and `team.py` use it).
- `codex` and `agy` are optional; only needed if a team member is set to run through Codex or Antigravity CLI (`runner = "codex"` or `"antigravity"`; Antigravity runs single members only and does not host teams).

## Install

### Claude Code

```
claude plugin marketplace add Iceberg-Engineering/herdr
claude plugin install teams@herdr
```

Uninstall: `claude plugin uninstall teams@herdr`

### GitHub Copilot CLI

To be confirmed by [docs/copilot-check.md](docs/copilot-check.md):

```
copilot plugin marketplace add Iceberg-Engineering/herdr
copilot plugin install teams@herdr
```

Alternative, direct from the repo (also to be confirmed):

```
copilot plugin install Iceberg-Engineering/herdr:plugin
```

Uninstall: `copilot plugin uninstall teams`

Install Copilot CLI itself with npm (`npm install -g @github/copilot`) or GitHub's installer, not as a snap: in testing, Copilot CLI installed as a snap did not run the plugin's hooks (it is sandboxed), so no team activity was recorded.

The Copilot manifest is `plugin/plugin.json`, with hooks in `plugin/copilot-hooks.json`. The Claude hooks are in `plugin/hooks/hooks.json`.

## Use

Create or update a team from inside the project repo by asking the agent:

- "create team": runs the `create-team` skill. It reads the repo, proposes a roster, and writes `team/` plus the generated agent files after you approve.
- "update team": runs the `update-team` skill. It compares `team/team.toml` `base_version` with the plugin's current base, summarises the changelog and proposes changes for review.

Start a team:

- Claude Code: plain `claude`. Börje is the default agent because `create-team` sets `"agent": "borje"` in `.claude/settings.json`.
- Copilot CLI: `copilot --agent borje`.

## State

The hooks record team activity under `$XDG_STATE_HOME/herdr-teams`, or `~/.local/state/herdr-teams` when that is unset. `status.json` there is the snapshot for the Herdr strip. Delete the directory to reset. The Herdr strip reads only the default `~/.local/state/herdr-teams` and does not follow `$XDG_STATE_HOME`; to use the strip, keep the default location.

The hooks also record what a team produces, from the results of its tool calls: pull requests from `gh pr create`, branches pushed for the first time (`* [new branch]` in `git push`), commits (the `[branch sha] subject` line of `git commit`), and claude.ai artifacts and docs published with the artifact and docs tools. Each is kept once, with the member who made it and the active plan, the newest 100 per session. Nothing is fetched to find them. In Claude Code the hook runs only after Bash and MCP tool calls; Copilot CLI hooks have no matcher, so there it runs after every tool call (about 40 ms, and it returns at once when there is nothing to keep).

Tokens count input, cache writes and output, not cache reads. Claude Code tokens are read from the session transcripts. Copilot CLI tokens are read from Copilot's session log, `~/.copilot/session-state/<session>/events.jsonl` (`$COPILOT_HOME` instead of `~/.copilot` when set): Börje gets the main agent's usage, each member the usage of its sub-agent runs.

## Herdr strip

A Herdr mod that shows your running teams as a strip of columns (phase, parts, checks, tokens, members and what they are doing), with a detail panel and a live feed per member. The detail panel lists the feature's output (PRs, pushed branches, commits and published pages, with who made each) and opens a PR, branch or page in the browser on a click; it only opens `https://github.com/` and `https://claude.ai/` links. It reads the `status.json` the hooks write (see State). Amber means you need to act, so it marks only your own teams; a teammate's team that needs them shows a "waiting on <login>" note instead.

Install: run `python3 strip/install.py` from this repo (`--dry-run` shows what it would do). It copies the mod to `~/.config/herdr-app/mods/team/` and writes `~/.config/herdr-app/layouts/team.json`, a copy of the `main` layout with the strip added next to the tabs. It never touches `main.json`, and refuses to overwrite a `team.json` it did not write. Then switch to it:

```
herdr-app do layout.switch '{"name":"team"}'
```

Back to the normal layout: `herdr-app do layout.switch '{"name":"main"}'`, or press ctrl-alt-shift-escape.

Update: run the installer again. Uninstall: switch back to `main`, then delete `~/.config/herdr-app/mods/team` and `~/.config/herdr-app/layouts/team.json`.

### Sharing status with the team

Off by default. To show teammates' columns (and let them see yours), set this in the project's `team/team.toml`, each of you in your own clone:

```
share_status = true
```

Status is pushed to the hidden ref `refs/team-status/<login>` on the repo's `origin` and the others' refs are fetched, about every 30 seconds while Herdr runs. It never touches your branches, working tree or index. The shared status is readable by everyone who can read the repo, so use sharing only in private repos. Your status is shared only while Herdr is running with the strip; set `share_status` back to `false` (or end the team) and your ref is deleted the next time Herdr runs with the strip. The others' fetched copies appear as `refs/remotes/team-status/*` in your clone (visible in `git branch -r`).

Shared per team: `project`, `feature`, `phase`, `parts` (total, done), `checks`, `needs_you` (member, question), `finish`, `tokens`, `started`, `last_event`, `started_by`, and `members` with `id`, `name`, `role`, `status`, `task`, `started`, `tokens`. Free text is scrubbed first: paths are cut to their file name, and URL credentials and secret-like tokens are replaced. Never shared: repo paths, branch, plan path, output (PRs, branches, commits, pages), session ids, transcript paths, feed lines, models and runners, or anything else in `status.json`.

Your login is taken from `gh` (`gh auth login` once); without it the local part of your git `user.email` is used. Everyone needs push access to the repo. If sharing fails, the strip shows a "sharing paused" note and `share-error.txt` in the state directory says why.

Kristofer does the same: `python3 strip/install.py`, `share_status = true` in his clone's `team/team.toml`, and `gh auth login`.

## Releases

Every plugin release adds an entry to `plugin/base/CHANGELOG.md` (even "No base changes."); its top heading must match the plugin version in both manifests.
