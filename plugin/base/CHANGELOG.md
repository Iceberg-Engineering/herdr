# Base changelog

Every plugin release adds an entry here, even a one-line "No base changes." entry; the top heading must equal the plugin version.

## 0.1.5

No base changes. A new `PostToolUse` hook records what a team produces: pull requests from `gh pr create`, branches pushed for the first time, commits, and claude.ai artifacts and docs it publishes. The Herdr strip's detail panel lists them for the current feature under Output (who made each, when; PRs, branches on GitHub and pages open on a click), and a finished feature keeps its PRs and pages under Recent features. They stay in `status.json` on this machine and are never shared. A team with no feature in progress shows no phase bar; its column and detail panel say "no feature in progress" instead of an empty bar.

## 0.1.4

No base changes. Copilot agent files (`.github/agents/<id>.agent.md`) now set `model` from the member's tier: `strong` is `claude-opus-5.5`, `balanced` `claude-sonnet-5.5`, `fast` `claude-haiku-5.5`. A model the Copilot account lacks falls back to the session model. Run `team.py generate` to update existing teams; `team.py check` reports their Copilot files as out of date until then.

## 0.1.3

No base changes. Copilot CLI sub-agents now show as members of their parent session's team instead of each appearing as a separate empty team.

## 0.1.2

No base changes. Copilot CLI teams now show tokens, read from Copilot's session log (`session-state/<session_id>/events.jsonl`); `create-team` first checks that the folder is a git repo and offers `git init`.

## 0.1.1

The `gemini` runner is removed (Google no longer supports Gemini CLI for coding). A team with `runner = "gemini"` must change it to `antigravity` (needs `agy`, logged in) or `host`, otherwise `team.py check` fails. New runner `antigravity` (Google's `agy` CLI) with its commands in Börje's text: checker with `--mode plan`, builder with `--mode accept-edits`, the brief inside `-p`.

## 0.1.0

First base. Member texts are neutral (`team/members/<id>.md`, no tool front matter). Börje can run members on other tools (codex, claude, copilot, gemini) from the shell. New placeholder `plans_dir`; the `model` placeholder is gone (tiers live in `team/team.toml`). Every base member file has the `<!-- base above, project below -->` marker and a `## This project` stub; each `[[member]]` may record its base file as `base`. Multi-repo `repos` lists every repo as a sibling path.
