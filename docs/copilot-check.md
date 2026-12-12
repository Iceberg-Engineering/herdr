# Copilot CLI check for the `teams` plugin

Run these steps on the machine with Copilot CLI and fill in each `Result:` line (ok / failed / what you saw). Do not paste repo content or secrets. Needs `python3` 3.11+ and `jq` (install: `sudo apt install jq`, `brew install jq`, or your package manager).

Install Copilot CLI with npm (`npm install -g @github/copilot`) or GitHub's installer, not as a snap. In testing, Copilot CLI installed as a snap did not run the plugin's hooks (it is sandboxed): no session was recorded. Check with `command -v copilot`; a path under `/snap/` means the snap.

State dir used below: `~/.local/state/herdr-teams` (or `$XDG_STATE_HOME/herdr-teams`).

## 1. Install the plugin

Try the marketplace form:

```
copilot plugin marketplace add Iceberg-Engineering/herdr
copilot plugin install teams@herdr
```

If that fails, try the direct form:

```
copilot plugin install Iceberg-Engineering/herdr:plugin
```

Then `copilot plugin list`. You should see `teams` (the current version, see `plugin/plugin.json`).

Result (which form worked, any error text):

## 2. Skills are visible

```
copilot skill list
```

(`copilot skill list` is the documented form; the `/skills` slash command inside `copilot` is unconfirmed. Try whichever exists.) You should see `create-team` and `update-team`.

Result:

## 3. Create a team in a scratch repo

```
d=$(mktemp -d) && cd "$d" && git init && git -c user.name=t -c user.email=t@t commit --allow-empty -m init
copilot
```

Say: `create team` and ask for two members (for example a developer and a reviewer). Approve when it proposes. Afterwards:

```
python3 -I <plugin>/bin/team.py check
ls .github/agents/
```

`<plugin>` is the installed plugin dir (`find ~/.copilot -path '*/bin/team.py' -path '*teams*'`, then drop `/bin/team.py`). You should see `check` report ok, and `.github/agents/borje.agent.md` plus one file per member.

Result:

## 4. Börje starts and sees the AGENTS.md section

```
copilot --agent borje
```

Ask: `Who are you, and what does AGENTS.md say about the team?` You should get Börje, and a mention of the `## Team` section (plans dir, generated agent files).

Result:

## 5. Hooks fire

After one prompt in the session from step 4:

```
jq '[.teams[] | {tool, members: [.members[] | {id, status, has_task: (.task != null)}]}]' ~/.local/state/herdr-teams/status.json
```

You should see `"tool": "copilot"` and a member `borje`. (Do not `cat` the raw file; it holds your username, repo and paths.)

Result:

If the file is missing:

- Sessions are only recorded in a repo that has `team/team.toml`. Make sure you are in the scratch repo from step 3 and that file exists.
- Check whether `${PLUGIN_ROOT}` expanded. Safe debug: in the scratch repo, create a repo-level hooks file with an absolute path. Set `P` to the plugin dir from step 3 and run:

```
P=/absolute/path/to/plugin; mkdir -p .github/hooks
printf '%s\n' "{\"version\": 1, \"hooks\": {\"SessionStart\": [{\"type\": \"command\", \"bash\": \"python3 -I $P/bin/record.py --tool copilot\", \"timeoutSec\": 5}], \"UserPromptSubmit\": [{\"type\": \"command\", \"bash\": \"python3 -I $P/bin/record.py --tool copilot\", \"timeoutSec\": 5}]}}" > .github/hooks/teams-debug.json
```

- Restart `copilot --agent borje` (trust the folder if asked), send a prompt and run the step 5 `jq` again. If it works now, the plugin's `${PLUGIN_ROOT}` path or variable is the problem. Then delete it: `rm .github/hooks/teams-debug.json`
- Check which events fire at all (PascalCase names, `SubagentStart` in particular):

```
mkdir -p .github/hooks
printf '%s\n' '{"version": 1, "hooks": {"SessionStart": [{"type": "command", "bash": "echo SessionStart >> /tmp/hook-fired.txt || true", "timeoutSec": 5}], "PreToolUse": [{"type": "command", "bash": "echo PreToolUse >> /tmp/hook-fired.txt || true", "timeoutSec": 5}], "SubagentStart": [{"type": "command", "bash": "echo SubagentStart >> /tmp/hook-fired.txt || true", "timeoutSec": 5}], "Stop": [{"type": "command", "bash": "echo Stop >> /tmp/hook-fired.txt || true", "timeoutSec": 5}]}}' > .github/hooks/teams-marker.json
```

- Run a prompt that uses a tool and a sub-agent, then `sort /tmp/hook-fired.txt | uniq -c`. Clean up: `rm .github/hooks/teams-marker.json /tmp/hook-fired.txt`
- Run the recorder by hand: `echo '{}' | python3 -I <plugin>/bin/record.py --tool copilot; echo $?` (should exit 0 and never print errors).
- If tool calls are being denied or blocked while the plugin is installed, remove the plugin (`copilot plugin uninstall teams`) and report it. The hook commands end in `|| true` so they should never fail.

Debug result:

## 6. Tools are not blocked or slowed

Hooks run synchronously on `PreToolUse`. In `copilot --agent borje` ask: `Run ls in this directory and tell me the output.` Note whether it ran without a prompt delay or error from the hook, and roughly how long the tool call took (under a second extra is expected).

Result:

## 7. Sub-agent shows up

Ask Börje: `Have one of the team members list the files in the repo root (read-only), then report.` Then:

```
jq '[.teams[] | {tool, members: [.members[] | {id, status, has_task: (.task != null)}]}]' ~/.local/state/herdr-teams/status.json
```

You should see that member (with its task) in the team, running or done, and exactly one team per Copilot session: the sub-agent must not show up as a team of its own (`jq '[.teams[] | select(.tool == "copilot")] | length' ~/.local/state/herdr-teams/status.json` gives 1 with one Copilot session open).

Result:

## 8. Tokens

The recorder reads Copilot's token usage from its session log, `~/.copilot/session-state/<session_id>/events.jsonl` (`session.usage_record` events; `$COPILOT_HOME` instead of `~/.copilot` when set). After the sub-agent run in step 7 and one more prompt:

```
jq '[.teams[] | select(.tool == "copilot") | {tokens, members: [.members[] | {id, tokens}]}]' ~/.local/state/herdr-teams/status.json
```

You should see the team's `tokens` as a number above 0 (not `null`), `borje` with a number above 0, and the member from step 7 with a number (above 0 once its usage is in the log). Members that never ran show `0`, or `null` for members on another runner. Also note if `/usage` in the session shows similar totals.

Result:

## 9. What to send back

- Every `Result:` line above, as ok / failed plus the minimal observation. Before sending, replace any home path with `~` and any repo name with `<repo>` (this includes the output of `plugin list`, `check` and `ls` in steps 1-3).
- The field names from step 8 (skimmed).
- From `status.json`, only this, never the raw file (it contains `user`, `repo`, `branch` and paths):

  ```
  jq '[.teams[] | {tool, members: [.members[] | {id, status, has_task: (.task != null)}]}]' ~/.local/state/herdr-teams/status.json
  ```

- No repo content, prompts, usernames, repo names, branches or paths, and no secrets.
