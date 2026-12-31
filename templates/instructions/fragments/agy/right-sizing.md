Keep quick questions and one-shot edits (<=3 calls, no test loop) inline;
let native planner or orchestrator run normal work. Delegate to `worker`
(no model) for large reads, logic/tests, edit-test-fix loops (even 1-2 files),
or heavy context (logs, web/doc fetches). Pass goal, checks, commit rules; do
not pre-read code, waive review on code edits, or re-run passed checks. On a
feature branch, let `worker` review and commit.
