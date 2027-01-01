<h1 align="center">
  <img src="docs/towel-banner.svg" alt="towel" width="840">
</h1>

A single-dev, local-only framework for coding agents in Antigravity (`agy`), OpenCode (`opencode`), and Claude Code (`claude`).

> "A towel is about the most massively useful thing an interstellar hitchhiker can have." (Douglas Adams)

Modern coding harnesses already ship planning modes, compaction, sandboxes, and orchestration models. `towel` (v20.0, formerly `llm-agent-framework`) adds the four pieces you still want in every repo: private cross-session memory, a fresh-context read-only diff reviewer, a worker subagent for noisy tasks, and deterministic git and memory hooks. It runs on Python 3.9+ stdlib with no third-party dependencies, no daemon, and no cloud account.

```text
your-repo/
  AGENTS.md                 # <=550 words: project commands and unwritten rules
  .towel/                   # gitignored in host repo, tracked in .towel/.git
    notes.md                # cross-session memory (100-line / 8 KB cap)
    notes/                  # topic leaves loaded on demand
    tasks/                  # lightweight TODOs (worked inline via `do <id>`)
    tools/                  # probe.py, notes_check.py, tasks_list.py
    towel.json              # harness, version, and AGY model stamp
  .agents/ | .opencode/ | .claude/
                            # 4 slash commands, worker + reviewer, safety hooks

Daily loop:
  towel -> /towel-explore -> build (with worker) -> /towel-review -> commit
```

## Built for one developer, locally

`towel` is designed for a single developer working on a local machine. When you scaffold a project, `towel` adds `.towel/` to the host `.gitignore` and initializes a separate git repository at `.towel/.git`. Your project gotchas, architectural notes, and scratch TODOs stay versioned on your machine without showing up in team pull requests or requiring a hosted memory service.

Because everything is local, there is no shared sync protocol, no user permission model, and no server to operate. If you run a multi-developer engineering team that needs shared org-wide agent configuration, central policy enforcement, or hosted telemetry, `towel` is the wrong tool.

## Benchmark: v15.7 vs v20.0

Measured over 10 feature steps on [`jknofe/paper-hole`](https://github.com/jknofe/paper-hole) starting from commit [`03a20ac`](https://github.com/jknofe/paper-hole/commit/03a20acea4a96e5b7bad441100d7a6ea64a55d2a) in OpenCode (`v2.5.1`), using identical models (`claude-agent/opus` for main and reviewer, `claude-agent/sonnet` for worker), the same `150k` compaction threshold, and identical starting notes.

| Metric | v15.7 (`f659942`) | towel 20.0 (`ddeb8a7`) | Delta |
| --- | ---: | ---: | ---: |
| API-equiv USD (Opus 5.5 / Sonnet 5.5) | $11.29 | $9.85 | -$1.44 (-12.7%) |
| Total tokens | 23.63M | 15.99M | -7.65M (-32.4%) |
| Main Opus 5.5 cost (turns) | $4.71 (123) | $2.78 (79) | -$1.93 (-40.9%) |
| Peak main context (compactions) | 156,451 (1) | 122,900 (0) | -33,551 (-21.4%) |
| Total turns / tool calls | 406 / 606 | 312 / 440 | -94 / -166 (-23.2% / -27.4%) |
| Wall-clock | 2,397.1s | 2,440.0s | +42.9s (+1.8%) |
| Tests / parity check | 179 / pass | 177 / pass | equal parity |

`towel 20.0` delegated 9 of the 10 steps to `worker` with zero review waivers, and all 9 workers ran their own checks, spawned `reviewer`, and committed directly on the feature branch. That is a single run per arm (`n=1`): wall-clock is a wash (`+1.8%`), and because peak context stayed at `122,900`, OpenCode auto-compaction was not triggered live on v20.0. See [docs/benchmark/README.md](docs/benchmark/README.md) for the exact 10-step playbook, scripts, prompts, and detailed results.

## Quickstart

Clone the repo and run `install.sh`:

```bash
git clone https://github.com/jknofe/towel.git
cd towel
./install.sh
```

`install.sh` adds a `towel` shell function to `~/.zshrc` or `~/.bashrc` (replacing any previous `init-agent` or `towel` block). It uses your local checkout in place (`TOWEL_HOME`), fast-forward pulls from `origin` when configured, and runs `python3 "$TOWEL_HOME/towel.py" "$@"`. Open a new shell or `source ~/.zshrc` (or `~/.bashrc`), then initialize a project:

```bash
cd your-project

# Interactive setup
towel

# Non-interactive setup or upgrade
towel --harness agy -y
towel --harness opencode -y
towel --harness claude -y
```

A successful run prints a one-line summary:

```text
.towel: notes.md  |  AGENTS.md + .agents  |  project: your-project  |  harness: agy  |  v20.0
```

Inside your coding agent, run `/towel-explore` once so it detects your build, test, and lint setup, asks for any unwritten rules, and fills the `GENERATED:project-context` block in `AGENTS.md`. From then on, work as usual, run `/towel-review` before committing non-trivial diffs, and drop follow-ups with `/towel-task`.

To uninstall the shell command, delete the `# >>> towel >>>` block from `~/.zshrc` or `~/.bashrc`.

## What you get

### Private project memory

`.towel/notes.md` is loaded automatically at session start and checked by `.towel/tools/notes_check.py`. It enforces a hard cap of 100 lines and 8,000 bytes, flags backticked repository paths that no longer exist, and checks links to topic leaves under `.towel/notes/`. On Claude Code, `notes_check.py --link` symlinks leaves with `paths:` frontmatter into `.claude/rules/towel-notes-*.md`.

### Fresh-context read-only reviewer

`/towel-review` spawns the `reviewer` subagent in a clean context window. `reviewer` is restricted to a read-only shell allowlist (`git diff`, `git show`, `git log`, `git status`, `grep`, `rg`, `cat`, `ls`, `head`, `tail`, `wc`, `gh pr view`, `gh pr diff`, `gh pr checks`, `gh run view`), checks the diff against your stated goal, covering tests, and `.towel/notes.md`, and returns `BLOCKING:` and `NOTE:` items with `VERDICT: PASS` or `VERDICT: FIX`.

### Lean worker subagent

The `worker` subagent handles context-heavy jobs such as CI log triage, wide searches, and bounded multi-step edits from a self-contained brief so the main session stays small. It runs covering checks on changed files, spawns `reviewer` for code diffs over about 30 lines (fixing `BLOCKING:` items until `VERDICT: PASS`), and commits on a feature branch when the brief asks for it. `reviewer_guard.py` prevents `worker` from spawning any subagent other than `reviewer` or downgrading the configured reviewer model.

### Deterministic safety hooks

Shell and turn-end hooks enforce rules in code instead of relying on prompt compliance. `git_guard.py` blocks merges on the default branch, pushes targeting the default branch, `gh pr merge`, and commits containing a `Co-Authored-By` trailer. `towel_repo_clean.py` blocks ending a turn while `.towel/` has uncommitted changes and heals a missing `.towel/.git`.

## Commands and model configuration

All slash commands use the `towel-` prefix so they do not collide with built-in harness commands such as Claude Code's `/review`.

| Command | Arguments | What it does |
|---|---|---|
| `/towel` | `[models\|upgrade\|switch <harness>\|notes]` | CLI guide for changing models, upgrading, switching harnesses, and running `notes_check.py`. |
| `/towel-explore` | `[focus]` | Runs `probe.py`, asks for exact check commands, tool constraints, unwritten rules, and domain terms, then updates `AGENTS.md` and `.towel/notes.md`. |
| `/towel-review` | `[focus]` | Spawns a fresh read-only `reviewer` subagent on the current diff and fixes `BLOCKING:` items until `VERDICT: PASS`. |
| `/towel-task` | `[list\|tree\|add <id> <idea>\|archive <id>]` | Lists, graphs, creates, or archives TODOs under `.towel/tasks/` (`<id>/task.md` or `<id>.md`). Run a task inline with `do <id>` or unattended with `/goal do <id>`. |

### Choosing subagent models

`towel --models` is probe-free and accepts any provider/model string (including `#variant` suffixes) or `inherit` (aliases: `clear`, `none`, `-`).

```bash
# Show current models (add --list to query available models / tiers)
towel --models
towel --models --list

# Pin any provider/model mix (OpenCode example)
towel --models --worker google/gemini-2.5-flash --reviewer anthropic/claude-opus-4-5

# Inherit the active session model
towel --models --worker inherit --reviewer inherit
```

On OpenCode and Claude Code, `model:` is omitted on `worker` and `reviewer` by default so switching models in your session applies immediately. On AGY, defaults are `worker: "Gemini Helium (High)"` and `reviewer: "Gemini Neon (High)"`, stored in `.towel/towel.json` and enforced by `.agents/hooks/agy_model_hook.py` via `PreToolUse` `overwrite` (AGY custom agent frontmatter rejects explicit model IDs and resolves `model: pro` to Helium). If your AGY plan does not include Gemini Neon, run `towel --models --reviewer inherit` (or set both roles to `inherit`). All model choices survive `towel -y` upgrades.

## Harness support

| Component | `agy` | `opencode` | `claude` |
|---|---|---|---|
| Instructions | `AGENTS.md` | `AGENTS.md` | `AGENTS.md` + `CLAUDE.md` (`@AGENTS.md`) |
| Commands | `.agents/skills/towel*/SKILL.md` | `.opencode/commands/towel*.md` | `.claude/skills/towel*/SKILL.md` |
| Load `.towel/notes.md` | `SessionStart` hook | `opencode.json` `instructions` | `SessionStart` hook (`autoMemoryEnabled: false`, also after `compact`) |
| Compaction (~150k) | `PreInvocation` nudge (`agy_context_watch.py`) | 100k delegation cue + 150k safe-idle auto-compact + `towel-recovery` pointer (`towel.js`) | `CLAUDE_AUTOCOMPACT_PCT_OVERRIDE=40` + `PreCompact` prompt |
| Path-scoped leaves | on demand (or subdir `AGENTS.md`) | on demand | `notes_check.py --link` -> `.claude/rules/towel-notes-*.md` |
| Git safety guard | `.agents/hooks.json` (`PreToolUse`) | `.opencode/plugins/towel.js` | `.claude/settings.json` (`PreToolUse`) |
| Clean `.towel/` guard | `.agents/hooks.json` (`Stop`) | `.opencode/plugins/towel.js` (`experimental.idle`) | `.claude/settings.json` (`Stop`) |
| `worker` subagent | `.agents/agents/worker.md` (`Gemini Helium (High)` via `agy_model_hook.py`) | `.opencode/agents/worker.md` (inherits session model) | `.claude/agents/worker.md` (inherits session model) |
| `reviewer` subagent | `.agents/agents/reviewer.md` (`Gemini Neon (High)` via `agy_model_hook.py`) | `.opencode/agents/reviewer.md` (read-only permissions) | `.claude/agents/reviewer.md` (read-only hook) |

GitHub Copilot support was removed in v20.0. On `agy`, select the built-in `Orchestrator` model for routine plan/execute splitting inside your main session; use `worker` for noisy context isolation and `/towel-review` for independent diff checks.

## Tools and hooks

All shared Python hooks detect the harness protocol automatically: AGY gets camelCase protojson with exit `0`, while Claude Code and OpenCode get exit `2` on `PreToolUse` denials (`git_guard.py`, `reviewer_guard.py`), JSON `{"decision": "block", ...}` with exit `0` on `Stop` (`towel_repo_clean.py`), and plain stdout with exit `0` on `SessionStart` (`notes_session.py`, Claude Code only).

| File | Scope | Role |
|---|---|---|
| `.towel/tools/probe.py` | All harnesses | Detects build, test, and lint commands, dependency manifests, and docs for `/towel-explore`. |
| `.towel/tools/notes_check.py` | All harnesses | Checks `.towel/notes.md` size cap, dead cited paths, missing leaf links, and unlinked leaves; supports `--session` and `--link`. |
| `.towel/tools/tasks_list.py` | All harnesses | Prints a read-only TODO table (`list`) or dependency graph (`tree`) for `.towel/tasks/`. |
| `git_guard.py` | All harnesses | Blocks default-branch merges and pushes, `gh pr merge`, and `Co-Authored-By` commit trailers. |
| `towel_repo_clean.py` | All harnesses | Blocks ending a turn while `.towel/` has uncommitted edits and heals a missing `.towel/.git`. |
| `notes_session.py` | `agy`, `claude` | Injects `.towel/notes.md` and up to 3 freshness flags at session start. |
| `reviewer_guard.py` | `agy`, `claude` | Enforces the read-only shell allowlist in `reviewer` and blocks unauthorized subagent spawns in `worker`. |
| `agy_model_hook.py` | `agy` | Rewrites `invoke_subagent`'s `Model` argument from `.towel/towel.json`. |
| `agy_context_watch.py` | `agy` | Checks `transcriptPath` once per user turn (`invocationNum == 0`) and shows a one-time reminder at 150k tokens to commit notes and run `/compact`. |
| `.opencode/plugins/towel.js` | `opencode` | Wires `git_guard.py`, `towel_repo_clean.py`, the 100k delegation cue, 150k safe-idle auto-compaction, and the `towel-recovery` instruction entry inside OpenCode. |

## Upgrading and switching harnesses

Re-run `towel -y` to upgrade an existing scaffold, or `towel --harness <new> -y` to switch harnesses. This replaces the old `/framework-update` merge workflow:

- Moves legacy `.ai/` to `.towel/` automatically from v15.7, keeping full `.git` history, `notes.md`, `notes/`, and `tasks/`.
- Preserves `GENERATED:project-context` in `AGENTS.md`, subagent `model:` lines (OpenCode and Claude Code; AGY strips any stale `model:` line so `agy_model_hook.py` stays in charge), custom top-level hook blocks in `.agents/hooks.json`, `autoMemoryEnabled`, `env`, custom `hooks`, and custom `permissions.allow` entries in `.claude/settings.json`, and user keys (`model`, `provider`, MCP servers, extra `instructions`, custom `compaction` policies) in `.opencode/opencode.json` while rewriting `.ai/notes.md` to `.towel/notes.md`.
- Moves retired framework files to `.towel/.upgrade-backup/<old-version>/` (upgrade) or `.towel/.harness-backup/<old-harness>/` (harness switch) and leaves user-added files untouched.

Compared to v15.7, v20.0 drops GitHub Copilot, the `/task` state machine and 1,922-line `tasks.py`, `/framework-update` and its `updater` subagent, `/framework-models` headless probes, and the old compaction diagnostics in favor of the minimal ~150k setup above.

## Development and tests

The test suite uses Python 3.9+ stdlib plus `node` (for `tests/test_opencode_plugin.py`). Run template invariants and all 15 unit test modules from the repo root:

```bash
python3 tests/check_templates.py
for t in tests/test_*.py; do python3 "$t" || exit 1; done
```

See [TESTING.md](TESTING.md) for what each test module covers and [CONCEPT.md](CONCEPT.md) for design background.
