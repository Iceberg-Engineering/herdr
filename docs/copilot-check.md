# Copilot CLI check for the `teams` plugin

Run these steps on the machine with Copilot CLI and fill in each `Result:` line (ok / failed / what you saw). Do not paste repo content or secrets. Needs `python3` 3.11+.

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

Then `copilot plugin list`. You should see `teams` (version 0.1.0).

Result (which form worked, any error text):

## 2. Skills are visible

```
copilot skill list
```

Or start `copilot` and type `/skills`. You should see `create-team` and `update-team`.

Result:

## 3. Create a team in a scratch repo

```
mkdir /tmp/scratch-team && cd /tmp/scratch-team && git init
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
cat ~/.local/state/herdr-teams/status.json
```

You should see `"tool": "copilot"` and a member `borje`.

Result:

If the file is missing:

- Check whether `${PLUGIN_ROOT}` expanded. Safe debug: copy the plugin's `copilot-hooks.json` into the scratch repo as `.github/hooks/teams.json`, replace `${PLUGIN_ROOT}` with the absolute plugin path, restart `copilot --agent borje` (trust the folder if asked), send a prompt, and look at `status.json` again. If it works now, the plugin hook path or variable is the problem. Delete the copied file afterwards.
- Check that PascalCase events fire at all: temporarily add `"bash": "date >> /tmp/hook-fired.txt"` to a `.github/hooks/` copy for `SessionStart` and `SubagentStart` and see which lines appear.
- Run the recorder by hand: `echo '{}' | python3 -I <plugin>/bin/record.py --tool copilot; echo $?` (should exit 0 and never print errors).

Debug result:

## 6. Tools are not blocked or slowed

Hooks run synchronously on `PreToolUse`. In `copilot --agent borje` ask: `Run ls in this directory and tell me the output.` Note whether it ran without a prompt delay or error from the hook, and roughly how long the tool call took (under a second extra is expected).

Result:

## 7. Sub-agent shows up

Ask Börje: `Have one of the team members list the files in the repo root (read-only), then report.` Then:

```
cat ~/.local/state/herdr-teams/status.json
```

You should see that member (with its task) in the team, running or done.

Result:

## 8. Token data in session logs

Find the newest session and list field names only, not content:

```
d=$(ls -dt ~/.copilot/session-state/*/ | head -1); echo "$d"
jq -r 'paths | map(tostring) | join(".")' "$d/events.jsonl" | sed 's/\.[0-9]\+\(\.\|$\)/.N\1/g' | sort -u | head -200
jq -r '.type // .event // empty' "$d/events.jsonl" | sort | uniq -c
grep -o -i '"[a-z_]*token[a-z_]*"' "$d/events.jsonl" | sort | uniq -c
```

Paste the output of these (field and event names only). Also note if `/usage` in the session shows token totals.

Result:

## 9. What to send back

- Every `Result:` line above.
- The field names from step 8.
- No repo content, prompts, file paths beyond the ones named here, or secrets.
