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

The hooks record team activity under `$XDG_STATE_HOME/herdr-teams`, or `~/.local/state/herdr-teams` when that is unset. `status.json` there is the snapshot for the Herdr strip. Delete the directory to reset.

Tokens count input, cache writes and output, not cache reads. Claude Code tokens are read from the session transcripts. Copilot CLI tokens are read from Copilot's session log, `~/.copilot/session-state/<session>/events.jsonl` (`$COPILOT_HOME` instead of `~/.copilot` when set): Börje gets the main agent's usage, each member the usage of its sub-agent runs.

## Releases

Every plugin release adds an entry to `plugin/base/CHANGELOG.md` (even "No base changes."); its top heading must match the plugin version in both manifests.
