# towel: Concept

State: 2027-01-01, v20.1 (`towel`, formerly `llm-agent-framework`).

`towel` is a local-only, single-developer add-on for coding agents in
Antigravity (`agy`), OpenCode (`opencode`), and Claude Code (`claude`). It runs
on Python 3.9+ stdlib with zero third-party dependencies.

The earlier v1 to v15.7 concept and revision history (8,066 lines, sections 1 to
113) is preserved in git history at tags `v15.7` and `v20.0`:
`git show v20.0:CONCEPT.md`. Historical measurement notes live under
[docs/history/](docs/history/README.md).

## Scope and non-claims

Modern coding harnesses already provide planning modes, sandboxes, compaction,
and orchestration models. `towel` does not re-implement them. It adds only the
pieces that stay missing in day-to-day solo development:

1. Private cross-session memory that stays out of team PRs.
2. Fresh-context, read-only code review.
3. Context-isolating worker subagents on a selectable model.
4. Deterministic shell and turn-end hooks for git and memory rules.
5. Lightweight local TODOs under `.towel/tasks/`.

`towel` is not a team platform. There is no shared sync server, no org-wide
policy engine, and no hosted memory service.

## Architecture

### 1. Local memory (`.towel/`)

Scaffolding adds `.towel/` to the host `.gitignore` and initializes a separate
git repository at `.towel/.git`.

- `.towel/notes.md` is the always-loaded hub, capped at 100 lines and 8,000
  bytes. It holds lasting, non-derivable decisions, gotchas, and user
  corrections with reason and evidence. It never holds repository structure
  digests, which the ETH Zurich context-file evaluation showed add cost without
  improving task success.
- `.towel/notes/<topic>.md` leaves are opened on demand. On Claude Code,
  `notes_check.py --link` symlinks leaves with `paths:` frontmatter into
  `.claude/rules/towel-notes-*.md`.
- Notes are written at handoff, blocker, or closeout (and immediately on user
  corrections), not after every step.
- `.towel/tools/notes_check.py` checks the size cap, backticked paths that no
  longer exist, missing leaf links, and unlinked leaves.
- `towel_repo_clean.py` blocks ending a turn while `.towel/` has uncommitted
  edits and heals a missing `.towel/.git`.

### 2. Fresh-context code review (`/towel-review` + `reviewer`)

Asking the session that wrote code to review its own diff misses bugs.
`/towel-review` spawns the `reviewer` subagent in a clean context window.

- Triggered for behavior, security, or logic changes (~30+ lines). Trivial
  styling, copy, or config edits skip review.
- Read-only enforcement: `reviewer` is restricted to a shell allowlist
  (`git diff`, `git show`, `git log`, `git status`, `grep`, `rg`, `cat`, `ls`,
  `head`, `tail`, `wc`, `gh pr view`, `gh pr diff`, `gh pr checks`,
  `gh run view`). `const.REVIEWER_SHELL` and `ALLOWED` in
  `templates/hooks/reviewer_guard.py` must stay identical (enforced by
  `tests/test_reviewer_guard.py`).
- Output format: `BLOCKING:` items, `NOTE:` items, and `VERDICT: PASS` or
  `VERDICT: FIX`. Every `BLOCKING:` item is fixed until `VERDICT: PASS`.
- Start a fresh `reviewer` session per change; reuse a session only to verify
  fixes on the same diff.

### 3. Context-isolating worker (`worker`)

The `worker` subagent keeps the main session small and cheap by taking
context-heavy reads, log triage, and edit-test-fix loops (even in 1 to 2 files)
from a self-contained brief.

- Right-sizing triggers on loop/context weight rather than file count: quick
  questions and one-shot edits (<= 3 calls, no test loop) stay inline; noisy
  work and test loops go to `worker`.
- On a feature branch, `worker` runs covering checks on changed files, spawns
  `reviewer` for non-trivial code diffs, fixes `BLOCKING:` items until
  `VERDICT: PASS`, and commits directly without handing back to main for
  redundant re-checks.
- `reviewer_guard.py` prevents `worker` from spawning any subagent other than
  `reviewer` or overriding the configured reviewer model on `agy` and `claude`
  (OpenCode enforces read-only reviewer permissions via
  `.opencode/agents/reviewer.md`).

### 4. Deterministic hooks

Rules that can be checked mechanically live in hooks instead of relying on
prompt compliance in long contexts. All shared Python hooks auto-detect the
harness protocol: AGY receives camelCase protojson with exit `0`; Claude Code
and OpenCode receive exit `2` on `PreToolUse` denials and JSON on `Stop`.

| Hook | Enforces |
| --- | --- |
| `git_guard.py` | Blocks merges on the default branch, pushes targeting the default branch, `gh pr merge`, and `Co-Authored-By` commit trailers (including `-C`, `--git-dir`, `-F`, and `rtk` wrappers). |
| `towel_repo_clean.py` | Blocks turn end while `.towel/` is dirty and recreates a missing `.towel/.git`. |
| `reviewer_guard.py` | Enforces the read-only shell allowlist in `reviewer` and blocks unauthorized subagent spawns or reviewer model overrides in `worker`. |
| `notes_session.py` | Injects `.towel/notes.md` and up to 3 freshness flags at session start (`agy`, `claude`). |
| `agy_model_hook.py` | Rewrites `invoke_subagent`'s `Model` argument from `.towel/towel.json` (`agy` only, since AGY custom agent frontmatter rejects explicit model IDs). |
| `agy_context_watch.py` | One-time reminder at 150k tokens on `PreInvocation` (`invocationNum == 0`) to commit notes and run `/compact` (`agy` only). |
| `.opencode/plugins/towel.js` | Wires `git_guard.py` and `towel_repo_clean.py`, adds a 100k delegation cue, triggers 150k safe-idle auto-compaction (only when `.towel/` is clean and no subagents are busy), and writes a deterministic `towel-recovery` pointer after compaction (`opencode` only). |

### 5. Lightweight tasks (`.towel/tasks/`)

Tasks are plain markdown files at `.towel/tasks/<id>/task.md` (or `<id>.md`)
with `status` and `Done when` checkboxes. `.towel/.current` (gitignored) marks
an active task. `.towel/tools/tasks_list.py` provides read-only `list` and
`tree` views. `do <id>` or `/goal do <id>` works a task inline while delegating
noisy steps to `worker`.

## One command set across three harnesses

All commands use the `towel-` prefix to avoid colliding with built-in harness
commands such as Claude Code's `/review`.

| Command | Role |
| --- | --- |
| `/towel` | Guide for `towel --models`, upgrades, harness switches, and `notes_check.py`. |
| `/towel-explore` | Runs `.towel/tools/probe.py`, asks for check commands and unwritten rules, updates `AGENTS.md` (`GENERATED:project-context`, max 300 tokens) and `.towel/notes.md`. |
| `/towel-review` | Spawns a fresh read-only `reviewer` on the current diff. |
| `/towel-task` | Lists, graphs, creates, or archives TODOs under `.towel/tasks/`. |

| Component | `agy` | `opencode` | `claude` |
| --- | --- | --- | --- |
| Instructions | `AGENTS.md` | `AGENTS.md` | `AGENTS.md` + `CLAUDE.md` (`@AGENTS.md`) |
| Commands | `.agents/skills/towel*/SKILL.md` | `.opencode/commands/towel*.md` | `.claude/skills/towel*/SKILL.md` |
| Load `.towel/notes.md` | `SessionStart` hook | `opencode.json` `instructions` | `SessionStart` hook (`autoMemoryEnabled: false`) |
| Compaction (~150k) | `agy_context_watch.py` nudge | 100k cue + 150k safe-idle compact + `towel-recovery` | `CLAUDE_AUTOCOMPACT_PCT_OVERRIDE=40` + `PreCompact` |
| Safety hooks | `.agents/hooks.json` | `.opencode/plugins/towel.js` | `.claude/settings.json` |
| Default subagent models | `worker`: `Gemini Helium (High)`, `reviewer`: `Gemini Neon (High)` | Inherit session model | Inherit session model |

`towel --models` is probe-free and accepts any provider/model string, alias
(`sonnet`, `opus`, `haiku`), or `inherit` (`clear`, `none`, `-`). All model
choices survive `towel -y` upgrades.

### Deterministic upgrades and harness switches

`towel -y` upgrades an existing scaffold in place and migrates legacy v15.7
`.ai/` repositories to `.towel/` with full git history. `towel --harness <new> -y`
switches harnesses. Both preserve `GENERATED:project-context`, `.towel/` git
history, subagent model pins, and user settings (`hooks.json`, `settings.json`,
`opencode.json`), moving retired files to `.towel/.upgrade-backup/` or
`.towel/.harness-backup/`.

## Protocol and bounded footprint

`AGENTS.md` stays short (<= 550 words, normative text imperative, notes
telegraphic) and carries six protocol rules:

1. Load `.towel/notes.md` at session start; write lasting non-derivable notes
   at handoff, blocker, or closeout and run `notes_check.py`.
2. Check every changed file (logic gets covering tests + lint; declarative
   files get a validator/linter; docs need no tests).
3. Commit `.towel/` in its own repo by explicit path, never `add -A` or into
   the host repo.
4. Never commit on, push to, or merge into the default branch unasked; stop at
   the feature branch or PR.
5. Never add a `Co-Authored-By` trailer.
6. Track active TODOs in `.towel/tasks/` and `.towel/.current`.

## What was cut from v15.7

v20.0 removed everything that real use across 10 repositories showed was either
redundant with modern harnesses or too heavy to carry:

- GitHub Copilot support (lacked subagent and hook parity).
- The `/task` state machine and 1,922-line `tasks.py` (replaced by plain
  markdown TODOs and read-only `tasks_list.py`).
- `/framework-update` and the `updater` subagent (replaced by deterministic
  `towel -y`).
- `/framework-models` headless probes (replaced by probe-free `towel --models`).
- `context_watch.py`, OpenCode's compaction TUI alert, and JSONL compaction
  diagnostics (replaced by the minimal ~150k layer above).
- Repository structure digests (retired earlier after external and internal
  measurements showed +20% to +23% cost with no success gain).

## What was measured

Historical benchmark rounds from v5 to v15.7 are summarized in
`git show v20.0:CONCEPT.md` (Part II) and `docs/history/`. The three findings
that shaped v20.x:

- Context-file digests hurt cost without improving task success (ETH Zurich
  evaluation; `docs/history/agents-md-paper-response.md`), while explicit
  project tool/command names in `AGENTS.md` get used reliably.
- Mandatory multi-stage spec/build chains cost 2.1x to 2.5x the direct path
  without improving pass rates, so planning stays native to the harness.
- In a 10-step feature replay on `jknofe/paper-hole` from `03a20ac` in OpenCode
  `2.5.1` (`n=1` per arm, `claude-agent/opus` main and reviewer,
  `claude-agent/sonnet` worker, 150k compaction threshold;
  [docs/benchmark/README.md](docs/benchmark/README.md)):

| Metric | v15.7 (`f659942`) | towel 20.0 (`ddeb8a7`) | Delta |
| --- | ---: | ---: | ---: |
| API-equiv USD (Opus 5.5 / Sonnet 5.5) | $11.29 | $9.85 | -$1.44 (-12.7%) |
| Total tokens | 23.63M | 15.99M | -7.65M (-32.4%) |
| Main Opus 5.5 cost (turns) | $4.71 (123) | $2.78 (79) | -$1.93 (-40.9%) |
| Peak main context (compactions) | 156,451 (1) | 122,900 (0) | -33,551 (-21.4%) |
| Total turns / tool calls | 406 / 606 | 312 / 440 | -94 / -166 (-23.2% / -27.4%) |
| Wall-clock | 2,397.1s | 2,440.0s | +42.9s (+1.8%) |
| Tests / parity check | 179 / pass | 177 / pass | equal parity |

`towel 20.0` delegated 9 of 10 steps to `worker` with zero review waivers, and
all 9 workers ran checks, spawned `reviewer`, and committed on the feature
branch. Because peak context stayed at `122,900`, OpenCode auto-compaction was
not triggered live on v20.0.

## Rule for future changes

- Keep instructions in `AGENTS.md` only, in plain imperative English with no em
  dashes.
- Keep `const.REVIEWER_SHELL` and `ALLOWED` in
  `templates/hooks/reviewer_guard.py` identical.
- Any new template, hook, or tool must serve one of the pillars above and pass
  `python3 tests/check_templates.py` plus all `tests/test_*.py` suites
  ([TESTING.md](TESTING.md)).
- Update this document when behavior changes so `CONCEPT.md` stays accurate
  instead of accumulating another revision log.
