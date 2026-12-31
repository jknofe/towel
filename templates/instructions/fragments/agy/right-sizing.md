Do small reads/edits (1-2 files) directly; let the harness's native planner
or orchestrator handle normal work. Delegate context-heavy work (CI logs, wide
searches, web/doc fetches, investigations) or bounded multi-step edits/tests to
`worker` (never a generic agent; pass no model) with a self-contained brief
(paths, commands, checks, stop conditions, review waiver).
