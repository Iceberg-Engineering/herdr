## Team

This project has an agent team led by Börje.

- Start with plain `claude`. Börje is the default agent here. With Copilot, start with `copilot --agent borje`.
- The team is defined in `team/`: `team/team.toml` has the roster, the checks and the finish mode, and `team/members/<id>.md` has each member's text.
- The files under `.claude/agents/` and `.github/agents/` are generated from `team/`. Do not edit them by hand.
- Plans are written to `{{plans_dir}}/<date>-<topic>.md`.
- Routines run as `general-purpose` on purpose.
