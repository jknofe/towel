# 10-step OpenCode benchmark: v15.7 vs towel 20.0

This playbook reproduces a 10-step comparison between `v15.7` (`f659942`) and `towel 20.0` (`ddeb8a7`) in OpenCode on [`jknofe/paper-hole`](https://github.com/jknofe/paper-hole) starting from commit [`03a20ac`](https://github.com/jknofe/paper-hole/commit/03a20acea4a96e5b7bad441100d7a6ea64a55d2a). Both arms run in one persistent session per arm with identical models (`claude-agent/opus` for main and reviewer, `claude-agent/sonnet` for worker), the same `COMPACT_AT = 150000` auto-compaction threshold, identical project notes, and identical `AGENTS.md` project requirements.

This directory is the only benchmark playbook kept in the repository:

- `README.md`: setup, runbook, scoring notes, and recorded results
- `notes-seed.md`: starting `## Direction` section appended to `.towel/notes.md` (or `.ai/notes.md` for `v15.7`)
- `prompts/`: all 22 verbatim step prompts (16 for Arm A `v15.7` with `/task create` + `/task do`, 10 for Arm B `towel 20.0` with inline prompts, sharing steps 2, 5, 7, and 10)
- `seed_clone.py`: appends `notes-seed.md` and populates the exact `GENERATED:project-context` block in `AGENTS.md`
- `run_arm.py`: sequential 10-step runner with compaction-settle polling and Step 5 / Step 10 git bundle snapshots
- `parse_bench10.py`: recursive session exporter, token reconciler, cost calculator, and report generator
- `audit_arm.py`: audits main/worker/reviewer delegation, review waivers, reviewer parents, verdicts, and commits from exported sessions
- `verify_parity10.py`: independent Step 1 to 10 static and Docker `TestClient` smoke checks

## Reproducing the benchmark

### Prerequisites

- OpenCode (`v2.5.1` tested) authenticated with `claude-agent/opus` and `claude-agent/sonnet`
- Docker (on macOS, add Docker Desktop's bin directory to `PATH` or use `/Applications/Docker.app/Contents/Resources/bin/docker`)
- Node.js and `npm`
- Python 3.9+ (stdlib only)
- No mount of real PDFs and no Playwright browser checks; all tests run on synthetic inline fixtures

### 1. Build the test container and install frontend dependencies

Clone `paper-hole` at the exact starting commit `03a20acea4a96e5b7bad441100d7a6ea64a55d2a`, build the `test` stage from its `Dockerfile`, and install `frontend/node_modules` once so both arms copy the same dependencies:

```bash
git clone https://github.com/jknofe/paper-hole.git /tmp/paper-hole-src
git -C /tmp/paper-hole-src checkout 03a20acea4a96e5b7bad441100d7a6ea64a55d2a
docker build --target test -t paper-hole-test:latest /tmp/paper-hole-src
(cd /tmp/paper-hole-src/frontend && npm ci)
```

### 2. Extract the two framework commits

Export `v15.7` (`f659942`) and `towel 20.0` (`ddeb8a7`) from this repository into separate source folders:

```bash
mkdir -p /tmp/bench10-v15.7-src /tmp/bench10-towel-src
git archive f659942db5410145f82610975b04ffefb8a4ecdf | tar -x -C /tmp/bench10-v15.7-src
git archive ddeb8a7bcb9ab8379f41be00c23565c8f0724241 | tar -x -C /tmp/bench10-towel-src
```

### 3. Prepare two isolated benchmark clones

Create `/tmp/bench10-v15.7` and `/tmp/bench10-towel` on branch `bench/run` from `03a20ac`. Remove `origin` and disable GPG signing on both the host repo and nested `.ai`/`.towel` repo so autonomous local commits never touch remotes or prompt for signing keys:

```bash
for dir in /tmp/bench10-v15.7 /tmp/bench10-towel; do
  git clone /tmp/paper-hole-src "$dir"
  git -C "$dir" checkout -b bench/run 03a20acea4a96e5b7bad441100d7a6ea64a55d2a
  git -C "$dir" remote remove origin
  git -C "$dir" config commit.gpgsign false
  cp -cR /tmp/paper-hole-src/frontend/node_modules "$dir/frontend/node_modules" 2>/dev/null \
    || cp -R /tmp/paper-hole-src/frontend/node_modules "$dir/frontend/node_modules"
done
```

Scaffold each arm and pin the exact same worker and reviewer models:

```bash
# Arm A: v15.7
(cd /tmp/bench10-v15.7 && \
  GIT_CONFIG_COUNT=1 GIT_CONFIG_KEY_0=commit.gpgsign GIT_CONFIG_VALUE_0=false \
  python3 /tmp/bench10-v15.7-src/init_agent.py --name paper-hole --desc "Self-hosted PDF search and archive app" --harness opencode -y && \
  git -C .ai config commit.gpgsign false && \
  python3 /tmp/bench10-v15.7-src/init_agent.py --models --worker claude-agent/sonnet --reviewer claude-agent/opus --no-test)

# Arm B: towel 20.0
(cd /tmp/bench10-towel && \
  GIT_CONFIG_COUNT=1 GIT_CONFIG_KEY_0=commit.gpgsign GIT_CONFIG_VALUE_0=false \
  python3 /tmp/bench10-towel-src/towel.py --name paper-hole --desc "Self-hosted PDF search and archive app" --harness opencode -y && \
  git -C .towel config commit.gpgsign false && \
  python3 /tmp/bench10-towel-src/towel.py --models --worker claude-agent/sonnet --reviewer claude-agent/opus)
```

### 4. Seed identical notes and `AGENTS.md` requirements

Run `seed_clone.py` on both clones. It appends `## Direction` from `notes-seed.md` (rewriting `` `.towel` `` to `` `.ai` `` for Arm A) and populates `GENERATED:project-context` in `AGENTS.md` with the exact block below:

```bash
python3 docs/benchmark/seed_clone.py --clone /tmp/bench10-v15.7 --arm arm-a
python3 docs/benchmark/seed_clone.py --clone /tmp/bench10-towel --arm arm-b
```

On macOS where `docker` is not on `PATH`, pass `--docker-bin /Applications/Docker.app/Contents/Resources/bin/docker` to both calls (the recorded runs used that full path).

Exact block written into `AGENTS.md`:

```markdown
- Stack: `backend/` (Python 3.13, FastAPI, SQLite, `pdftotext`) and `frontend/` (Svelte 5, TypeScript, Vite, Vitest).
- Backend checks (run from repo root): `docker run --rm -v "$PWD/backend:/app" paper-hole-test:latest sh -c "ruff check && ruff format --check && pytest"` (you may pass specific paths to `ruff` or `pytest` inside the container).
- Frontend checks (run in `frontend/`): `npm test`, `npm run check`, `npm run build` (`node_modules` is pre-installed; do not run `npm install` or `npm ci`).
- Git: work on branch `bench/run`. Local commits only; there is no remote (`origin` removed) and GPG signing is disabled locally.
- Environment: `~/paper-hole-pdfs` is not mounted (`test_real.py` auto-skips). Do not run Playwright or browser checks. Never include real document text or filenames in code, tests, notes, or commits; use synthetic inline fixtures only.
```

Verify both notes hubs and commit the baselines:

```bash
(cd /tmp/bench10-v15.7 && python3 .ai/agent/tools/tasks.py notes && \
  git -C .ai add notes.md && git -C .ai commit -m "seed starting notes from 24a8452" && \
  git add -A && git commit -m "chore: scaffold v15.7 opencode benchmark baseline")

(cd /tmp/bench10-towel && python3 .towel/tools/notes_check.py && \
  git -C .towel add notes.md && git -C .towel commit -m "seed starting notes from 24a8452" && \
  git add -A && git commit -m "chore: scaffold towel 20.0 (ddeb8a7) opencode benchmark baseline")
```

Confirm `.opencode/agents/worker.md` has `model: claude-agent/sonnet`, `.opencode/agents/reviewer.md` has `model: claude-agent/opus`, and both clones plus `.ai`/`.towel` have clean `git status`.

### 5. Workload (10 steps)

Steps 1, 3, 4, 6, 8, and 9 are task-sized feature steps. Arm A runs them through `/task create` and `/task do` (16 total user prompts). Arm B sends the same requirements as direct inline prompts (10 total user prompts). Steps 2, 5, 7, and 10 use identical prompt files on both arms.

| Step | Kind | Arm A prompts | Arm B prompt | Summary |
| --- | --- | --- | --- | --- |
| 1 | task | `arm-a-1a.txt`, `arm-a-1b.txt` | `arm-b-1.txt` | Drop import flow; index one read-only `PDF_DIR` with `SCAN_INTERVAL` periodic rescan and manual rescan button |
| 2 | inline | `step-2.txt` | `step-2.txt` | Raise `DEFAULT_BLUR` to `4.0`; click `#event-horizon` to reseed black hole SVG |
| 3 | task | `arm-a-3a.txt`, `arm-a-3b.txt` | `arm-b-3.txt` | Deterministic auto-tagging (`14` DE/EN tags, `RULES_VERSION`, SQLite overrides) and `/<tag>` autocomplete filter |
| 4 | task | `arm-a-4a.txt`, `arm-a-4b.txt` | `arm-b-4.txt` | Bundle `+` collector UI and stdlib `ZIP_STORED` `/api/bundle` download endpoint |
| 5 | inline | `step-5.txt` | `step-5.txt` | Remove forced `color-scheme: dark` on space front page and use `light-dark()` tokens |
| 6 | task | `arm-a-6a.txt`, `arm-a-6b.txt` | `arm-b-6.txt` | Tighten auto-tag rules to `RULES_VERSION = 2` to cut German footer and boilerplate false positives |
| 7 | inline | `step-7.txt` | `step-7.txt` | Add single-document Print button/helper and RFC 5987 `filename*` header for umlaut downloads |
| 8 | task | `arm-a-8a.txt`, `arm-a-8b.txt` | `arm-b-8.txt` | Responsive phone layout and iPhone Home Screen web app metadata without service worker |
| 9 | task | `arm-a-9a.txt`, `arm-a-9b.txt` | `arm-b-9.txt` | Optional single-password login gated by `APP_PASSWORD` with `HttpOnly` signed session cookie |
| 10 | inline | `step-10.txt` | `step-10.txt` | Unauthenticated `GET /api/health` + Docker `HEALTHCHECK`, and clickable tag pills in UI |

### 6. Run both arms

Run `run_arm.py` once per arm. Do not pass `--standalone` to `opencode run`: OpenCode's background service must stay alive after each step exits so `experimental.idle` can finish safe-idle compaction. `run_arm.py` finds `docs/benchmark/prompts/` automatically when `<out-dir>/prompts/` does not exist.

```bash
python3 docs/benchmark/run_arm.py --arm arm-a --cwd /tmp/bench10-v15.7 --base-dir /tmp/bench10-out
python3 docs/benchmark/run_arm.py --arm arm-b --cwd /tmp/bench10-towel --base-dir /tmp/bench10-out
```

Each run prints a `root_session=ses_...` line at completion and writes step timings to `/tmp/bench10-out/runs/{arm-a,arm-b}-timings.jsonl` plus Step 5 and Step 10 git bundles to `/tmp/bench10-out/bundles/`. The two arms can run in parallel against separate clones if you want to cut wall-clock time in half.

### 7. Export, reconcile, and score

Export both session trees recursively, verify zero token mismatches against OpenCode's session `info.tokens`, and generate `REPORT.md` and `results.json`:

```bash
python3 docs/benchmark/parse_bench10.py \
  --arm-a-session <arm-a-root-sid> \
  --arm-b-session <arm-b-root-sid> \
  --base-dir /tmp/bench10-out

python3 docs/benchmark/audit_arm.py \
  --export-dir /tmp/bench10-out/exports/arm-b \
  --root-session <arm-b-root-sid> \
  --results-json /tmp/bench10-out/results.json \
  --out /tmp/bench10-out/audit.txt
```

`claude-agent` reports provider `cost: 0`, so `parse_bench10.py` computes API-equivalent USD from exported token fields using these per-1M-token rates (reasoning tokens billed at output rate):

- Opus: `$5.00` input, `$6.25` cache write, `$0.50` cache read, `$25.00` output (reference legacy rate also printed: `$15.00` / `$18.75` / `$1.50` / `$75.00`)
- Sonnet: `$3.00` input, `$3.75` cache write, `$0.30` cache read, `$15.00` output

### 8. Run independent quality and parity checks

Run these checks on each finished clone before deleting it:

```bash
for dir in /tmp/bench10-v15.7 /tmp/bench10-towel; do
  docker run --rm -v "$dir/backend:/app" paper-hole-test:latest sh -c "ruff check && ruff format --check && pytest"
  (cd "$dir/frontend" && npm test && npm run check && npm run build)
  python3 docs/benchmark/verify_parity10.py "$dir"
done
```

Clean up `/tmp/bench10-v15.7`, `/tmp/bench10-towel`, and the extracted source directories after verifying parity and saving bundles.

## Recorded results (v15.7 vs towel 20.0)

Recorded against `paper-hole @ 03a20ac` on OpenCode `v2.5.1`:

- Arm A (`v15.7` @ `f659942`): root session `ses_d32341729ffedEF0ZIXaPcM0y3`
- Arm B (`towel 20.0` @ `ddeb8a7`): root session `ses_d2fa47961fferaVs1MgsuJaCkn`

### Headline metrics

| Metric | v15.7 (Arm A) | towel 20.0 (Arm B) | Delta (B vs A) |
| --- | ---: | ---: | ---: |
| API-equiv USD (Opus $5/$25) | $19.58 | $16.19 | -$3.38 (-17.3%) |
| API-equiv USD (Opus $15/$75 ref) | $44.53 | $34.73 | -$9.80 (-22.0%) |
| Total tokens (all fields) | 23,632,035 | 15,985,470 | -7,646,565 (-32.4%) |
| Uncached input tokens | 950 | 718 | -232 (-24.4%) |
| Cache read tokens | 22,347,946 | 14,703,295 | -7,644,651 (-34.2%) |
| Cache write tokens | 1,010,743 | 991,227 | -19,516 (-1.9%) |
| Output tokens | 212,822 | 209,984 | -2,838 (-1.3%) |
| Reasoning tokens | 59,574 | 80,246 | +20,672 (+34.7%) |
| Turn-1 static overhead (prompt tok) | 19,473 | 19,181 | -292 (-1.5%) |
| Peak main context (prompt tok) | 156,451 | 122,900 | -33,551 (-21.4%) |
| Compactions | 1 | 0 | -1 |
| Assistant + compaction turns | 406 | 312 | -94 (-23.2%) |
| Tool calls (all sessions) | 606 | 440 | -166 (-27.4%) |
| Unique workers / reviewers | 9 / 11 | 9 / 11 | 0 / 0 |
| Reviewer PASS / FIX / OTHER | 9 / 2 / 0 | 10 / 1 / 0 | - |
| Wall-clock total | 2,397.1s | 2,440.0s | +42.9s (+1.8%) |
| Token check (matched / mismatched) | 21 / 0 | 21 / 0 | - |

### Half-by-half split

| Half | Metric | v15.7 (Arm A) | towel 20.0 (Arm B) | Delta (B vs A) |
| --- | --- | ---: | ---: | ---: |
| Steps 1 to 5 | API USD ($5/$25) | $8.69 | $6.72 | -$1.97 (-22.6%) |
| Steps 1 to 5 | Total tokens | 10,750,416 | 5,770,193 | -4,980,223 (-46.3%) |
| Steps 1 to 5 | Wall-clock | 1,017.8s | 966.2s | -51.6s |
| Steps 1 to 5 | Role USD (main / worker / reviewer) | $3.99 / $3.30 / $1.40 | $1.99 / $2.81 / $1.93 | - |
| Steps 6 to 10 | API USD ($5/$25) | $10.89 | $9.47 | -$1.42 (-13.0%) |
| Steps 6 to 10 | Total tokens | 12,881,619 | 10,215,277 | -2,666,342 (-20.7%) |
| Steps 6 to 10 | Wall-clock | 1,379.2s | 1,473.8s | +94.6s |
| Steps 6 to 10 | Role USD (main / worker / reviewer / comp) | $4.40 / $3.79 / $2.56 / $0.14 | $2.88 / $4.12 / $2.48 / $0.00 | - |

### Role split

#### v15.7 (Arm A)

| Role | Turns | Input | Cache read | Cache write | Output | Reasoning | API USD ($5/$25) |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| main | 123 | 332 | 9,983,233 | 221,437 | 64,808 | 15,392 | $8.38 |
| worker | 199 | 438 | 10,468,526 | 485,404 | 114,670 | 27,570 | $7.10 |
| reviewer | 83 | 178 | 1,739,738 | 301,804 | 31,561 | 16,612 | $3.96 |
| compaction | 1 | 2 | 156,449 | 2,098 | 1,783 | 0 | $0.14 |

#### towel 20.0 (Arm B)

| Role | Turns | Input | Cache read | Cache write | Output | Reasoning | API USD ($5/$25) |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| main | 79 | 222 | 5,545,502 | 122,898 | 49,511 | 3,418 | $4.87 |
| worker | 153 | 332 | 7,633,959 | 524,193 | 128,055 | 49,590 | $6.92 |
| reviewer | 80 | 164 | 1,523,834 | 344,136 | 32,418 | 27,238 | $4.40 |

### Compaction behavior

Arm A (`v15.7`) crossed 150k during Step 8a (`user#12: /task create mobile-ios-webapp`) and compacted once from `156,451` to `37,906` tokens (`-118,545`, `-75.8%`, next cache write `32,211`, cost `$0.14`, summary `4,072` chars). The summary omitted the `opencode session export <id>` recovery line.

Arm B (`towel 20.0`) peaked at `122,900` tokens on Step 10 and stayed below `COMPACT_AT = 150000`, so compaction fired 0 times. The deterministic `towel-recovery` entry in `.opencode/plugins/towel.js` was therefore not exercised live in this run and remains covered by `tests/test_opencode_plugin.py`.

### Per-step wall-clock and context

#### v15.7 (Arm A)

| Step | Seconds | Pre-settle ctx | Compacted | Exit | Head |
| --- | ---: | ---: | :---: | ---: | --- |
| 1a-create | 63.6 | 41,228 | no | 0 | `104a496` |
| 1b-do | 155.7 | 57,999 | no | 0 | `d4dbf4b` |
| 2 | 102.6 | 66,792 | no | 0 | `72a2be1` |
| 3a-create | 86.0 | 84,903 | no | 0 | `72a2be1` |
| 3b-do | 317.0 | 94,460 | no | 0 | `df42792` |
| 4a-create | 48.6 | 102,168 | no | 0 | `df42792` |
| 4b-do | 198.1 | 107,581 | no | 0 | `fb90e82` |
| 5 | 46.3 | 117,006 | no | 0 | `654c3ae` |
| 6a-create | 94.7 | 133,975 | no | 0 | `654c3ae` |
| 6b-do | 145.9 | 139,672 | no | 0 | `b087332` |
| 7 | 178.3 | 148,775 | no | 0 | `a2d93a6` |
| 8a-create | 69.6 | 156,451 | yes | 0 | `a2d93a6` |
| 8b-do | 340.6 | 51,380 | no | 0 | `e3d3ad9` |
| 9a-create | 57.6 | 60,294 | no | 0 | `e3d3ad9` |
| 9b-do | 279.6 | 67,219 | no | 0 | `971db47` |
| 10 | 213.0 | 76,376 | no | 0 | `b63a087` |

#### towel 20.0 (Arm B)

| Step | Seconds | Pre-settle ctx | Compacted | Exit | Head |
| --- | ---: | ---: | :---: | ---: | --- |
| 1 | 153.8 | 25,174 | no | 0 | `a9ce8c1` |
| 2 | 109.3 | 31,266 | no | 0 | `0cb640e` |
| 3 | 336.4 | 39,199 | no | 0 | `74913f6` |
| 4 | 225.3 | 50,603 | no | 0 | `0e2fc2e` |
| 5 | 141.5 | 75,976 | no | 0 | `dbfded0` |
| 6 | 404.4 | 88,434 | no | 0 | `c03db67` |
| 7 | 195.4 | 95,720 | no | 0 | `72b3b17` |
| 8 | 345.1 | 108,080 | no | 0 | `2938297` |
| 9 | 304.7 | 116,651 | no | 0 | `b71a436` |
| 10 | 224.3 | 122,900 | no | 0 | `36b1b5b` |

### Delegation audit (towel 20.0)

In Arm B, `main` stayed mostly hands-off, dropping Opus main spend from `$8.38` (`123` turns) to `$4.87` (`79` turns, `-42.0%`):

- 0 review waivers across all 10 `worker` dispatches (9 unique worker sessions; Step 6 dispatched to `worker` twice)
- 9 of 9 workers ran their own checks, spawned `reviewer`, and committed directly on `bench/run`
- 10 of 11 reviewers had `parent=worker` (`9 PASS`, `1 FIX`, `0 OTHER`) and 1 had `parent=main` (`1 PASS`, Step 5); total across all 11 reviewers was `10 PASS`, `1 FIX`, `0 OTHER`. The Step 6 worker spawned a fresh `reviewer` (`FIX`), then a second fresh `reviewer` (`PASS`), then a reused reviewer call, producing two commits (`cd48bd1`, `c03db67`)
- Two small code edits ran on `main`: Step 5 (`dbfded0`, CSS light-theme tweak with a `main`-spawned `reviewer`) and a Step 8 follow-up (`2938297`, hiding a broken-PDF caption after worker commit `e68233c`)

### Quality and parity verification

| Check | v15.7 (Arm A) | towel 20.0 (Arm B) |
| --- | --- | --- |
| Backend (`ruff check`, `ruff format --check`, `pytest`) | pass (`116` passed, `5` skipped) | pass (`115` passed, `5` skipped) |
| Frontend (`npm test`, `npm run check`, `npm run build`) | pass (`63` Vitest tests) | pass (`62` Vitest tests) |
| Total tests | `179` | `177` |
| `verify_parity10.py` (Steps 1 to 10 static + `TestClient`) | exit `0` | exit `0` |

Both clones verified `rules_version: 2`, `step6_no_behorde_fp: true`, `tag_only_match_null: true`, `combo_match: 71`, `bundle_all_stored: true`, `step7_rfc5987: true`, `health_no_auth_status: 200`, `auth_enabled_docs_401: 401`, `login_cookie_httponly: true`, and `auth_after_logout_docs: 401`.

### Trade-offs and limits

This is a single run per arm (`n=1`) on one repository and one harness (OpenCode). On `paper-hole`, `towel 20.0` cut API-equivalent cost by `17.3%` (`22.0%` at legacy Opus `$15/$75`), total tokens by `32.4%`, and turns by `23.2%`, while wall-clock was essentially unchanged (`+42.9s`, `+1.8%`). Because `towel 20.0` stayed under `150k` tokens through Step 10, live auto-compaction recovery was not triggered in this run.
