# Testing `towel`

All automated checks use the Python stdlib (and `node` for `tests/test_opencode_plugin.py`):

```bash
python3 tests/check_templates.py
for t in tests/test_*.py; do echo "=== $t ==="; python3 "$t" || exit 1; done
```

| Test | Covers |
|---|---|
| `tests/check_templates.py` | No orphan templates, no unfilled `${slot}`, valid Python AST & JSON, no em dashes, `AGENTS.md` word budget (<=550 words), same commands across all 3 harnesses |
| `tests/test_agy.py` | `.agents/` scaffold layout, exact AGY tool names, valid hook JSON configs, `hooks:` relative path resolution, `agy_model_hook.py`, `agy_context_watch.py` |
| `tests/test_git_guard.py` | Default-branch merge/push, `gh pr merge`, `Co-Authored-By`, `rtk` unwrapping on both AGY protojson (exit `0`) and Claude/OpenCode (exit `2`) |
| `tests/test_towel_repo_clean.py` | Turn-end dirty `.towel/` guard and repo healing on AGY (`continuationActive`/`terminationReason`/`continue`) and Claude/OpenCode (`stop_hook_active`/`block`) |
| `tests/test_reviewer_guard.py` | Read-only shell allowlist (synced with `const.REVIEWER_SHELL`) and worker spawn guard on AGY and Claude Code |
| `tests/test_session_hook.py` | `notes_session.py` SessionStart injection on AGY (`injectSteps.systemMessage`) and Claude Code (plain stdout) |
| `tests/test_notes.py` | `notes_check.py` size caps, dead cited paths, broken/unlinked leaves, `--session` output |
| `tests/test_probe.py` | `probe.py` resolves the host repo root (not its parent) when run from `.towel/tools/probe.py` |
| `tests/test_tasks_list.py` | `tasks_list.py` table (`list`), `tree` dependencies/cycles, `.current` pointer, flags, nested & flat TODOs |
| `tests/test_notes_link.py` | `notes_check.py --link` `.claude/rules/towel-notes-*.md` symlinks and legacy `ai-notes-*.md` cleanup |
| `tests/test_models.py` | Probe-free `towel --models` with arbitrary provider/model strings and `inherit`/`clear` across `agy`, `opencode`, `claude` |
| `tests/test_opencode_config.py` | `.opencode/opencode.json` user key preservation, `.ai/notes.md` -> `.towel/notes.md` rewrite, legacy compaction block removal |
| `tests/test_opencode_plugin.py` | `.opencode/plugins/towel.js` syntax, project ownership guard, `git_guard.py` and `towel_repo_clean.py` wiring, `100k` `towel-context` cue, `150k` compaction and `towel-recovery` |
| `tests/test_settings.py` | `.claude/settings.json` hooks, permissions, and `autoMemoryEnabled` preservation |
| `tests/test_claude_md.py` | `CLAUDE.md` `@AGENTS.md` import handling |
| `tests/test_harness_switch.py` | Cross-harness switching (`agy`, `opencode`, `claude`) and v15.7 `.ai/` -> v20.0 `.towel/` lossless migration |
