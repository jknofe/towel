---
description: Drop, list, or archive lightweight cross-session TODOs under .towel/tasks/
---
Manage lightweight TODOs stored in `.towel/tasks/`. Work is done inline via
`do <id>` or `/goal do <id>` (there is no `/towel-task do` command).

- **List or tree** (empty request, `list`, or `tree`):
  Run `python3 ${tools_dir}/tasks_list.py` (or `python3 ${tools_dir}/tasks_list.py tree`)
  and show its output verbatim.
- **Add** (`add <id> <idea...>`, or `<id> <idea...>` when `<id>` is not `list`, `tree`, or `archive`):
  Write `.towel/tasks/<id>/task.md` directly with minimal frontmatter (`id`,
  `title`, `status: planned`, `updated: YYYY-MM-DD`, optional `depends:`) and
  sections `## Goal`, `## Done when` (concrete checkboxes; code changes include
  covering tests and lint), and `## Notes`. Do not interrogate the user; ask at
  most one short question only if a crucial requirement is ambiguous. Commit
  `.towel/tasks/<id>/task.md` in `.towel/.git`, then print the file path and
  how to run it later: `do <id>` or `/goal do <id>`.
- **Archive** (`archive <id>`):
  Verify `status: done` (ask first if not done), move `.towel/tasks/<id>` (or
  `<id>.md`) to `.towel/tasks/_archive/`, and commit `.towel/`.
- **Do a task**:
  Tell the user to run `do <id>` or `/goal do <id>` inline in any session (see
  `AGENTS.md` rule 6).

Request: ${arg_focus}
