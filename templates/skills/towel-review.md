---
description: Run a fresh-context read-only review of the current diff with the reviewer subagent
---
Run an adversarial, fresh-context review of the current changes using the
`reviewer` subagent. Do not review the diff yourself in place of spawning
`reviewer`.

1. Inspect what changed with `git status --short` and `git diff --stat` (plus
   `git diff --staged --stat` if changes are staged). If there is no diff, ask
   the user which commit range or branch to review.
2. Spawn a fresh `reviewer` subagent (passing no model override so its agent
   file controls the model; reuse an existing `reviewer` session only when
   re-reviewing fixes to the same diff). Include in the prompt:
   - The stated goal, constraints, and any focus from: ${arg_focus}
   - The diff command or range to inspect (e.g., `git diff` or `git diff main..HEAD`).
   - Exact covering checks and lint commands already run, with their exit
     status and key output (remember: `reviewer` cannot run tests).
3. Wait for `reviewer` to finish and report its findings verbatim
   (`BLOCKING:`, `NOTE:`, and `VERDICT: PASS` or `VERDICT: FIX`).
4. If the verdict is `VERDICT: FIX`:
   - Fix every `BLOCKING:` item with the smallest complete change.
   - Re-run only the covering checks for the files you touched.
   - Re-run `reviewer` on the updated diff until `VERDICT: PASS`.
   - Leave `NOTE:` items unfixed and summarize them for the user.
5. End with `Blocked on me`, `Changed`, `Found`.
