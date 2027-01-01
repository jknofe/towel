#!/usr/bin/env python3
"""Seed identical starting notes and AGENTS.md requirements into a benchmark clone."""
import argparse
import re
from pathlib import Path

CONTEXT_TEMPLATE = (
    "- Stack: `backend/` (Python 3.13, FastAPI, SQLite, `pdftotext`) and "
    "`frontend/` (Svelte 5, TypeScript, Vite, Vitest).\n"
    '- Backend checks (run from repo root): `{docker_bin} run --rm -v '
    '"$PWD/backend:/app" paper-hole-test:latest sh -c '
    '"ruff check && ruff format --check && pytest"` '
    "(you may pass specific paths to `ruff` or `pytest` inside the container).\n"
    "- Frontend checks (run in `frontend/`): `npm test`, `npm run check`, "
    "`npm run build` (`node_modules` is pre-installed; do not run `npm install` "
    "or `npm ci`).\n"
    "- Git: work on branch `bench/run`. Local commits only; there is no remote "
    "(`origin` removed) and GPG signing is disabled locally.\n"
    "- Environment: `~/paper-hole-pdfs` is not mounted (`test_real.py` auto-skips). "
    "Do not run Playwright or browser checks. Never include real document text or "
    "filenames in code, tests, notes, or commits; use synthetic inline fixtures only."
)


def main() -> None:
    ap = argparse.ArgumentParser(
        description="Append notes-seed.md and populate GENERATED:project-context in AGENTS.md."
    )
    ap.add_argument("--clone", required=True, help="Path to the benchmark clone.")
    ap.add_argument("--arm", choices=("arm-a", "arm-b"), required=True, help="Target arm.")
    ap.add_argument(
        "--docker-bin",
        default="docker",
        help="Docker binary path placed in AGENTS.md (default: docker).",
    )
    args = ap.parse_args()

    clone = Path(args.clone).resolve()
    seed_path = Path(__file__).resolve().parent / "notes-seed.md"
    notes_dir = ".ai" if args.arm == "arm-a" else ".towel"
    notes_path = clone / notes_dir / "notes.md"
    agents_path = clone / "AGENTS.md"

    if not notes_path.is_file():
        raise SystemExit(f"Missing target notes file: {notes_path}")
    if not agents_path.is_file():
        raise SystemExit(f"Missing target AGENTS.md: {agents_path}")

    existing_notes = notes_path.read_text(encoding="utf-8")
    if "## Direction" in existing_notes:
        raise SystemExit(f"Notes already seeded (found '## Direction'): {notes_path}")

    seed_raw = seed_path.read_text(encoding="utf-8")
    idx = seed_raw.find("## Direction")
    if idx < 0:
        raise SystemExit(f"Seed file missing '## Direction': {seed_path}")
    direction = seed_raw[idx:].strip() + "\n"
    if args.arm == "arm-a":
        direction = direction.replace("`.towel`", "`.ai`")

    notes_path.write_text(existing_notes.rstrip() + "\n\n" + direction, encoding="utf-8")

    ctx = CONTEXT_TEMPLATE.format(docker_bin=args.docker_bin)
    agents_text = agents_path.read_text(encoding="utf-8")
    pat = re.compile(
        r"(<!-- BEGIN GENERATED:project-context[^\n]*-->\n).*?"
        r"(\n<!-- END GENERATED:project-context -->)",
        re.S,
    )
    new_agents, n = pat.subn(lambda m: m.group(1) + ctx + m.group(2), agents_text)
    if n != 1:
        raise SystemExit(f"Expected 1 GENERATED:project-context block in {agents_path}, got {n}")
    agents_path.write_text(new_agents, encoding="utf-8")

    print(f"seeded {notes_path} and {agents_path} for {args.arm} (docker={args.docker_bin})")


if __name__ == "__main__":
    main()
