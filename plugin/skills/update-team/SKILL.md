---
name: update-team
description: Use when the user asks to update, upgrade or refresh the project's team (Börje and members) to the current plugin base.
---

# Update a project team

You bring the team in `team/` up to the current plugin base and propose the changes for the user to review. Nothing changes without the user's review. Do the steps in order.

## 0. Find the plugin

This file is `<plugin>/skills/update-team/SKILL.md`, so the plugin root is two levels above this skill's directory. If you were told this skill's base directory, use it. Otherwise find the plugin:

```
find ~/.claude/plugins ~/.copilot -path '*/bin/team.py' -path '*teams*' 2>/dev/null
```

If there are several matches, run `python3 -I <match> base-version` for each and use the one with the highest version. The plugin root is the directory above `bin/`. Below, `<plugin>` means that root. Always run `python3 -I <plugin>/bin/team.py ...`.

## 1. Compare versions

1. Read `base_version` from `team/team.toml`. If there is no `team/team.toml`, stop and suggest the create-team skill instead.
2. Get the current base version: `python3 -I <plugin>/bin/team.py base-version`.
3. If they are equal, tell the user the team is on the current base, run `team.py check` and, for a multi-repo team, `team.py drift` (both as in step 6), report the result and stop.

## 2. Read what changed

Read `<plugin>/base/CHANGELOG.md`. Each release has a `## X.Y.Z` entry, newest first. Take every entry newer than `base_version`, up to the current version. Summarise them for the user in a few lines.

## 3. Branch

Check that the working tree is clean (`git status`); if not, ask the user what to do with the changes. Create the branch `chore/update-team-<version>`, where `<version>` is the current base version.

## 4. Propose the changes

Every `team/members/<id>.md` and every base file in `<plugin>/base/members/` has the line `<!-- base above, project below -->`. The base part is everything above the marker; the project part is everything below it.

For each member:

1. Find its base file from the member's `base` key in `team/team.toml`: `<plugin>/base/members/<base>.md`. Only when `base` is missing, use the base file whose name equals the member's role exactly (for example role `reviewer` gives `reviewer.md`), and add `base = "<file stem>"` to the member. If neither works, ask the user which base file it came from, or whether to leave it alone.
2. Fill the base file's placeholders from `team/team.toml`: `{{name}}`, `{{role}}`, `{{project}}`, `{{plans_dir}}`. The new base part is everything above the marker in the filled base file.
3. Compare the new base part with the member's current base part (for example with `diff` on temporary copies). Show the user each difference.
4. On approval, replace the member's base part with the new one. Keep the marker line and everything below it exactly as it is.

Never change the `## This project` part (below the marker) without saying so. If a changelog entry calls for a change there, propose it separately and wait for the user.

Also compare, and propose changes for:

- `team/team.toml` against `<plugin>/base/team.example.toml`: new or renamed fields the changelog mentions. Keep the project's values.
- The `## Team` section of `AGENTS.md` against `<plugin>/base/agents-md-section.md` (`{{plans_dir}}` filled).

## 5. Bump and generate

1. Set `base_version` in `team/team.toml` to the current base version.
2. Regenerate the tool files from `team/`:

   ```
   python3 -I <plugin>/bin/team.py generate .
   ```

   Never edit `.claude/agents/` or `.github/agents/` files by hand. `team.py generate` deletes the generated files of removed members itself; the user reviews those deletions in the diff before committing.

## 6. Check

```
python3 -I <plugin>/bin/team.py check .
```

Fix every problem it prints and run it again until it prints `ok`.

For a multi-repo team (more than one entry in `repos`, each a sibling path relative to the repo root, for example `["../disc_golf", "../disc_golf_sw"]`), make the same changes in every repo in `repos`, run `team.py generate` and `team.py check` in each, then compare the current repo with every entry in `repos` that is not the current repo:

```
python3 -I <plugin>/bin/team.py drift . <entry>
```

It must print `same` for each of them. If `repos` contains `"."` next to other entries, propose changing it to sibling paths: `"."` points to a different repo depending on where the file is read. If it reports differences that were there before this update, show them to the user and ask which copy is right.

## 7. Commit or open a PR

Ask the user: commit on the branch, or a pull request. Add files by name (`team/team.toml`, the changed `team/members/<id>.md`, the generated files `team.py generate` printed, `AGENTS.md` if changed). Never use `git add -A` or `git add .`. Commit as `chore: update team to base <version>`. Push and open a pull request only when the user says so. For a multi-repo team, do the same in every repo.
