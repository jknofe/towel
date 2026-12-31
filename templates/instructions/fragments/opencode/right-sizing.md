Keep quick questions and one-shot edits (<=3 calls, no test loop) inline.
Delegate to `worker` (no model) for large reads, logic/tests, an
edit-test-fix loop, or heavy context (logs, searches, web/doc fetches), even
1-2 files. Pass goal, checks, commit rules; do not pre-read code, waive review
on code edits, or re-run passed checks. On a feature branch, let `worker`
review until `VERDICT: PASS` and commit.
