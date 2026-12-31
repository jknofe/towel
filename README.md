# towel

> *"A towel is about the most massively useful thing an interstellar hitchhiker can have."*
> — Douglas Adams, *The Hitchhiker's Guide to the Galaxy*

`towel` (v20.0, formerly `llm-agent-framework`) is a tiny, zero-bloat companion for coding agents across **Antigravity (`agy`)**, **OpenCode (`opencode`)**, and **Claude Code (`claude`)**.

Modern harnesses already ship planning modes, compaction, sandboxes, and orchestration models. **Towel** stays out of their way and packs only the four things you still want in every repo:

1. **Cross-session project memory (`.towel/notes.md`)** in a private, gitignored nested git repo (`.towel/.git`), auto-loaded at session start and checked by `.towel/tools/notes_check.py`.
2. **A fresh-context, read-only `reviewer` subagent** (plus `/towel-review`) that judges diffs against goals, covering tests, and `.towel/notes.md` gotchas, returning `BLOCKING:` / `NOTE:` items and `VERDICT: PASS|FIX`.
3. **A lean `worker` subagent** for context-heavy work (CI logs, wide searches, investigations) and bounded multi-step briefs, keeping your main session small.
4. **Deterministic safety hooks** blocking pushes/merges to the default branch, `Co-Authored-By` trailers, and turn ends with uncommitted `.towel/` edits.

### Why `towel`?

Just like a hitchhiker's towel, it is small, light, has almost no moving parts, and works everywhere you land—without turning your project into a heavy workflow engine. Everything lives in one tiny `.towel/` folder alongside a short requirements-only `AGENTS.md`.

## Harness support

| Component | `agy` | `opencode` | `claude` |
|---|---|---|---|
| Instructions | `AGENTS.md` | `AGENTS.md` | `AGENTS.md` + `CLAUDE.md` (`@AGENTS.md`) |
| Commands | `.agents/skills/{towel,towel-explore,towel-review,towel-task}/SKILL.md` | `.opencode/commands/{towel,towel-explore,towel-review,towel-task}.md` | `.claude/skills/{towel,towel-explore,towel-review,towel-task}/SKILL.md` |
| Auto-load `.towel/notes.md` | `SessionStart` hook | `opencode.json` `instructions` | `SessionStart` hook (`autoMemoryEnabled: false`, also after `compact`) |
| Context compaction (~150k) | `PreInvocation` nudge (`agy_context_watch.py`) | 150k safe-idle auto-compact + handoff pointer (`towel.js`) | `CLAUDE_AUTOCOMPACT_PCT_OVERRIDE=40` + `PreCompact` prompt |
| Path-scoped leaves | on demand (or subdir `AGENTS.md`) | on demand | `notes_check.py --link` -> `.claude/rules/towel-notes-*.md` |
| Git safety guard | `.agents/hooks.json` (`PreToolUse`) | `.opencode/plugins/towel.js` | `.claude/settings.json` (`PreToolUse`) |
| Clean `.towel/` guard | `.agents/hooks.json` (`Stop`) | `.opencode/plugins/towel.js` (`experimental.idle`) | `.claude/settings.json` (`Stop`) |
| `worker` subagent | `.agents/agents/worker.md` (`Gemini Helium (High)` via `agy_model_hook.py`) | `.opencode/agents/worker.md` (free/inherited) | `.claude/agents/worker.md` (free/inherited) |
| `reviewer` subagent | `.agents/agents/reviewer.md` (`Gemini Neon (High)` via `agy_model_hook.py`) | `.opencode/agents/reviewer.md` (read-only permissions) | `.claude/agents/reviewer.md` (read-only hook) |

GitHub Copilot was dropped in v20.0. On `agy`, select the built-in `Orchestrator` model for routine plan/execute splitting inside your main session; use `worker` for noisy context isolation and `/towel-review` for independent verification.

## Install

```bash
git clone <repo-url> towel
cd towel
./install.sh
```

`install.sh` adds a `towel` shell function to your `.zshrc` or `.bashrc` (replacing any legacy `init-agent` block).

## Usage

```bash
# Interactive setup in a project root
towel

# Non-interactive setup or upgrade
towel --harness agy -y
towel --harness opencode -y
towel --harness claude -y
```

### Commands inside your agent

All commands use the `towel-` prefix so they never clash with built-in slash commands (such as Claude Code's `/review` alias for `/code-review`):

- **`/towel [models|upgrade|switch <harness>|notes]`** — lightweight CLI guide so the agent can check/change models, upgrade or migrate `.ai/` -> `.towel/`, switch harnesses, and run `notes_check.py`.
- **`/towel-explore [focus]`** — runs `.towel/tools/probe.py`, asks what the code cannot tell it (exact check commands, required/forbidden tools, unwritten rules, domain terms), and writes the requirements block in `AGENTS.md` plus `.towel/notes.md`.
- **`/towel-review [focus]`** — spawns the fresh-context, read-only `reviewer` subagent on the current diff with your stated goal and check outputs, then fixes any `BLOCKING:` items until `VERDICT: PASS`.
- **`/towel-task [list|tree|add <id> <idea>|archive <id>]`** — lightweight cross-session TODO dropbox under `.towel/tasks/` (compatible with v15.7 `<id>/task.md` and flat `<id>.md`). There is no `/towel-task do`: run tasks inline with `do <id>` or unattended with `/goal do <id>`.

### Free model selection (`towel --models`)

No mandatory model gate and no headless probes. OpenCode and Claude omit `model:` on `worker` and `reviewer` by default so switching models in your session works immediately. Mix any providers (Claude, OpenAI, Gemini, proxies, `#variant` suffixes) freely:

```bash
# Show current models (add --list to list OpenCode models / native tiers)
towel --models
towel --models --list

# Pin any provider/model mix (OpenCode example)
towel --models --worker google/gemini-2.5-flash --reviewer anthropic/claude-opus-4-5

# Revert to inheriting the active session model
towel --models --worker inherit --reviewer inherit
```

On AGY, defaults are `worker: "Gemini Helium (High)"` and `reviewer: "Gemini Neon (High)"`, stored in `.towel/towel.json` and enforced deterministically by `.agents/hooks/agy_model_hook.py` via `PreToolUse` `overwrite` (because AGY custom agent frontmatter rejects explicit model IDs and resolves `model: pro` to Helium). All model choices (and omitted state) are preserved across `towel -y` upgrades.

## Deterministic tools and hooks

- **`.towel/tools/probe.py`** — detects build/test/lint commands, manifests, and existing docs for `/towel-explore`.
- **`.towel/tools/notes_check.py`** — checks `.towel/notes.md` size cap (100 lines / 8,000 bytes), dead cited repo paths, missing leaf links, and unlinked leaves under `.towel/notes/`. Pass `--session` for `SessionStart` injection or `--link` for Claude Code `.claude/rules/towel-notes-*.md` symlinks.
- **`.towel/tools/tasks_list.py`** — read-only TODO table (`list`) and dependency tree (`tree`) for `.towel/tasks/`, flagging blocked, stale, and done-with-unchecked items.
- **`git_guard.py`** — blocks `git merge` on the default branch, `git push` targeting it, `gh pr merge`, and any commit carrying a `Co-Authored-By` trailer.
- **`towel_repo_clean.py`** — blocks ending a turn while `.towel/` has uncommitted changes (and heals a missing `.towel/.git`).
- **`notes_session.py`** — injects `.towel/notes.md` (and up to 3 freshness flags) at session start on AGY and Claude Code.
- **`reviewer_guard.py`** — enforces the read-only shell allowlist in `reviewer` and prevents `worker` from spawning any subagent other than `reviewer` (or downgrading its configured model).
- **`agy_model_hook.py`** (AGY only) — rewrites `invoke_subagent`'s `Model` argument from `.towel/towel.json` so `reviewer` and `worker` always run on their exact configured models even inside `Orchestrator`.
- **`agy_context_watch.py`** (AGY only) — checks `transcriptPath` once per user turn (`invocationNum == 0`); once context reaches 150k tokens, shows a one-time reminder (resetting after `/compact`) to commit notes and run `/compact` at the next boundary.

All four Python hooks are dual-protocol: strict camelCase protojson with exit `0` on AGY, and snake_case / exit `2` on Claude Code and OpenCode.

## Upgrading & migrating from v15.7 (`.ai/`)

Re-running `towel -y` (or switching harness with `towel --harness <new> -y`) replaces the old `/framework-update` merge workflow:

- Automatically moves legacy **`.ai/` -> `.towel/`**, preserving the full `.git` commit history, `notes.md`, `notes/`, and `tasks/`.
- Preserves `GENERATED:project-context` in `AGENTS.md`, subagent `model:` lines, `autoMemoryEnabled` and `env` keys in `.claude/settings.json`, and user keys (`model`, `provider`, MCP servers, extra `instructions`, custom `compaction` policies) in `.opencode/opencode.json` while rewriting `.ai/notes.md` -> `.towel/notes.md`.
- Moves retired framework files to `.towel/.upgrade-backup/<old-version>/` (same harness) or `.towel/.harness-backup/<old-harness>/` (harness switch). User-added files (such as custom hooks) are left untouched.

## What was dropped in v20.0

- GitHub Copilot harness (`copilot`)
- Heavy `/task` state machine, `.ai/agent/task/*`, and 1,922-line `tasks.py` (replaced by lightweight `/towel-task` TODO dropbox + `tasks_list.py`, worked inline via `do <id>` or `/goal do <id>`)
- `/framework-update` and the `updater` subagent (replaced by deterministic `towel -y`)
- `/framework-models` and headless model probing (replaced by probe-free `towel --models`)
- `context_watch.py`, compaction TUI alert, JSONL diagnostics, and summary validation (replaced by minimal ~150k compaction: slim 150k clean-idle compact in `towel.js`, `CLAUDE_AUTOCOMPACT_PCT_OVERRIDE=40` + `PreCompact` in Claude Code, and `agy_context_watch.py` in AGY)

## Tests

```bash
python3 tests/check_templates.py
for t in tests/test_*.py; do python3 "$t" || exit 1; done
```
