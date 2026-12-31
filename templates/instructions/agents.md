# Agent: ${project_name}

Requirements only: check commands, unwritten rules, and workflow entry points,
${entry_note}. Read source for structure. Normative text imperative, notes
telegraphic; identifiers, paths, and commands verbatim.

## Right-sizing
Do small reads/edits (1-2 files) directly; let the harness's native planner
or orchestrator handle normal work. Delegate context-heavy work (CI logs, wide
searches, investigations) or bounded multi-step edits/tests to `worker` (never
a generic agent; pass no model) with a self-contained brief (paths, commands,
checks, stop conditions, review waiver).
Make the smallest complete change: reuse existing code/stdlib/dependencies; add
no unrequested option, abstraction or dependency; fix broken callers and add
tests per rule 2.

## Quality gate
For non-trivial changes (~30+ lines or logic edits), run `/towel-review` (or
have `worker` invoke `reviewer`) before committing or opening a PR. Fix every
`BLOCKING:` item and re-review until `VERDICT: PASS`; record `NOTE:` items
without expanding scope.

## Execution
Keep going when no input is needed; put status notes beside the next action.
Ask all questions together with `${ask_tool}` only when blocked or before
unrequested destructive actions (deleting data, force-pushing default branch,
editing outside this repo). End every run with `Blocked on me`, `Changed`,
`Found`.

## Protocol
1. `.towel/notes.md` is loaded at session start (read if absent); open
   `.towel/notes/<topic>.md` leaves on demand. At handoff, blocker or
   closeout, record lasting non-derivable decisions/gotchas with reason and
   evidence; record user corrections at once. Run
   `python3 .towel/tools/notes_check.py` after hub edits; split on size
   warnings.
2. Check every changed file: logic needs covering tests (not only one you
   named) and lint; declarative files (YAML, JSON, CMake, workflows) need a
   linter/validator, never value-comparing tests; docs/comments need no tests.
   Full suite, builds, CI and target runs are the user's.
3. Commit `.towel/` in its own repo by explicit path:
   `git -C .towel add <paths> && git -C .towel commit -m "<summary>"`, never
   `add -A` or into the host repo.${hook_note}
4. Never commit on or merge into the default branch unasked; work on a feature
   branch and stop at it or its PR.
5. Never add a `Co-Authored-By` trailer to a commit message.
6. Tasks live in `.towel/tasks/<id>/task.md` (or `<id>.md`) as lightweight
   TODOs; `.towel/.current` (gitignored) marks an active one. On `do <id>` or
   `/goal do <id>`, work it inline (delegating noisy steps to `worker`): set
   `status: in-progress` and `.towel/.current`, tick `Done when`, run rule 2
   checks and `/towel-review` for non-trivial diffs, set `status: done`, drop
   `.towel/.current`, commit `.towel/`.

## Workflows
| Command | What it does |
|---|---|
| `/towel` | Manage setup, subagent models, upgrades, harness switches, and notes checks. |
| `/towel-explore` | Ask what the code cannot tell you; record commands and rules below. |
| `/towel-review` | Fresh-context read-only review of the current diff. |
| `/towel-task` | Drop, list, or archive lightweight TODOs under `.towel/tasks/`. |

## Project requirements

${gen_begin}
${generated_body}
${gen_end}
