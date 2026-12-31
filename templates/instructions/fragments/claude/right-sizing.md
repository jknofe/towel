Do quick questions and known one-shot edits (<=3 tool calls, no test loop)
directly. Delegate to `worker` (never a generic agent; pass no model) when
reading large files, editing non-trivial logic/tests, running an
edit-test-fix loop, or pulling heavy context (logs, wide searches, web/doc fetches), even in
1-2 files. Brief paths, commands, checks, and stop conditions; let `worker`
run checks and `reviewer` until `VERDICT: PASS`.
