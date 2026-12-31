Do quick questions, short commands, and small reads/edits (1-2 files) directly.
Delegate to `worker` (never a generic agent; pass no model) whenever work pulls
heavy context (web/doc fetches, CI logs, wide or multi-repo searches) or spans
3+ files / multi-step code+test edits, using a self-contained brief (paths,
commands, checks, stop conditions, review waiver).
