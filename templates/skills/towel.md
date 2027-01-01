---
description: Manage towel setup, subagent models, upgrades, harness switches, and notes checks
---
Manage this project's `towel` setup using the deterministic CLI (never edit
framework files by hand when the CLI owns them).

Locate `towel.py` first: non-interactive shells skip `.zshrc`, so read
`towel_home` from `.towel/towel.json` (fallback: `$TOWEL_HOME` or `~/.towel`)
and run `python3 "<towel_home>/towel.py" ...`. If your sandbox blocks access to
that path, print the exact `towel ...` command for the user to run.

Common commands:
- **Show / list models:** `towel --models [--list]`
- **Set models (probe-free):** `towel --models --worker <M> --reviewer <M>`
  (pass `inherit` or `clear` to revert to the active session model).
  - AGY: stored in `.towel/towel.json` and applied immediately by
    `.agents/hooks/agy_model_hook.py` (no restart; never put explicit model
    names in `.agents/agents/*.md`).
  - OpenCode: writes `.opencode/agents/*.md` and runs `opencode reload`
    automatically. Any provider/model string works (Claude, OpenAI, Gemini).
  - Claude Code: writes `.claude/agents/*.md`; restart the session afterward.
- **Upgrade in place (or migrate `.ai/` -> `.towel/`):** `towel -y`
  (preserves notes, tasks, `GENERATED:project-context`, models, custom hooks;
  backs up retired files under `.towel/.upgrade-backup/`).
- **Switch harness (`agy`, `opencode`, `claude`):**
  `towel --harness <target> -y`, then tell the user to start the target CLI.
- **Notes check / Claude rule links:**
  `python3 ${tools_dir}/notes_check.py [--link]`
- **TODO list / tree:**
  `python3 ${tools_dir}/tasks_list.py [tree]`

Request: ${arg_focus}
