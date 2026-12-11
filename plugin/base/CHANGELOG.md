# Base changelog

Every plugin release adds an entry here, even a one-line "No base changes." entry; the top heading must equal the plugin version.

## 0.1.1

Members can run on `antigravity` (Google's `agy` CLI) as a runner; it replaces the earlier Google CLI runner, which Google no longer supports for coding. Börje's text has the new `agy` commands (checker with `--mode plan`, builder with `--mode accept-edits`; the brief goes inside `-p`) and notes that `agy` needs a prior interactive login.

## 0.1.0

First base. Member texts are neutral (`team/members/<id>.md`, no tool front matter). Börje can run members on other tools (codex, claude, copilot) from the shell. New placeholder `plans_dir`; the `model` placeholder is gone (tiers live in `team/team.toml`). Every base member file has the `<!-- base above, project below -->` marker and a `## This project` stub; each `[[member]]` may record its base file as `base`. Multi-repo `repos` lists every repo as a sibling path.
