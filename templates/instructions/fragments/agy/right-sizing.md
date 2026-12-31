Do quick questions and one-shot edits (<=3 tool calls, no test loop)
directly; let the native planner or orchestrator handle normal work. Delegate
to `worker` (never a generic agent; pass no model) when reading large files,
editing non-trivial logic/tests, running an edit-test-fix loop (even in 1-2
files), or pulling heavy context (logs, wide searches, web/doc fetches).
