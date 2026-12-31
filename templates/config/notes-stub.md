# Project Notes

<!-- Running memory for the agent: durable decisions, gotchas, domain
terms, unwritten rules, operational runbooks (validation loops, CI
quirks, merge-order rules), and pointers to related repos/paths this
project depends on. Write short entries and replace superseded ones.
Build/test/lint commands and project rules live in the AGENTS.md
project-requirements section (/towel-explore writes it). Do not duplicate
them here.
The test for what belongs in this file: the repository cannot state it
itself. A summary of code you just read fails that test and is not
written down anywhere; the code is the source of truth for structure,
and it is read on demand.
Keep project-wide rules and one-line topic links here. When the hub changes,
run `python3 .towel/tools/notes_check.py`. If it warns about size, move
topic details into linked leaves under .towel/notes/. Read the hub first and
open only the leaves a task needs.
On Claude Code, a gotcha for one directory or file pattern goes in a leaf
starting with `---`, `paths:`, quoted glob lines (`  - "src/api/**"`), `---`;
run `python3 .towel/tools/notes_check.py --link` to symlink it into
`.claude/rules/`. On AGY and OpenCode, leaves are read on demand. -->
