#!/usr/bin/env python3
"""Tests for `notes_check.py --link` (Claude path-scoped leaves + legacy cleanup).

Run: python3 tests/test_notes_link.py
"""
import os
import subprocess
import sys
import tempfile
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent
TOWEL = REPO / "towel.py"

FAILS = []
N = [0]
PREFIX = "towel-notes-"
LINE = ".claude/rules/towel-notes-*.md"


def check(cond, msg):
    N[0] += 1
    if not cond:
        FAILS.append(msg)


def init(root, harness):
    return subprocess.run(
        [sys.executable, str(TOWEL), "--name", "p", "--desc", "d",
         "--harness", harness, "-y"],
        cwd=root, capture_output=True, text=True,
    )


def project(harness="claude"):
    root = Path(tempfile.mkdtemp())
    subprocess.run(["git", "init", "-q"], cwd=root, check=True)
    init(root, harness)
    return root


def notes_check(root, *args):
    return subprocess.run(
        [sys.executable, str(root / ".towel/tools/notes_check.py"), *args],
        capture_output=True, text=True, cwd=root,
    )


def put(root, rel, text):
    p = root / rel
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(text, encoding="utf-8")


def leaf(*globs):
    return "---\npaths:\n" + "".join(f'  - "{g}"\n' for g in globs) + "---\n# Topic\n- gotcha\n"


def rules(root):
    d = root / ".claude/rules"
    return sorted(p.name for p in d.iterdir()) if d.is_dir() else []


def main():
    root = project("claude")
    put(root, "src/a.py", "x = 1\n")
    put(root, ".towel/notes/api.md", leaf("src/**"))
    put(root, ".towel/notes/plain.md", "# Plain\n- no frontmatter\n")

    # Legacy ai-notes-* symlink gets cleaned up.
    (root / ".claude/rules").mkdir(parents=True, exist_ok=True)
    os.symlink("../../.towel/notes/api.md", root / ".claude/rules/ai-notes-api.md")

    r = notes_check(root, "--link")
    check(r.returncode == 0, f"exit 0: {r.returncode}")
    check(rules(root) == [PREFIX + "api.md"], f"one new link, legacy gone: {rules(root)}")
    link = root / ".claude/rules" / (PREFIX + "api.md")
    check(link.is_symlink() and os.readlink(link) == "../../.towel/notes/api.md",
          "relative link into .towel/notes")
    gi = (root / ".gitignore").read_text().splitlines()
    check(gi.count(LINE) == 1, f"gitignore line added once: {gi}")

    # Idempotent
    r = notes_check(root, "--link")
    check("up to date (1 link)" in r.stdout, r.stdout)

    # User file with prefix untouched
    put(root, ".claude/rules/towel-notes-top.md", "user\n")
    put(root, ".towel/notes/top.md", leaf("src/**"))
    r = notes_check(root, "--link")
    check("exists and is not a link of this tool" in r.stdout, r.stdout)
    check((root / ".claude/rules/towel-notes-top.md").read_text() == "user\n",
          "user file preserved")
    (root / ".towel/notes/top.md").unlink()

    # Bad frontmatter flagged and not linked
    put(root, ".towel/notes/bad.md", "---\npaths: src/**\n---\n# x\n")
    notes_check(root, "--link")
    check(PREFIX + "bad.md" not in rules(root), "bad frontmatter not linked")
    check("not linked" in notes_check(root).stdout, "bad frontmatter flagged")
    (root / ".towel/notes/bad.md").unlink()

    # Dead glob flagged
    put(root, ".towel/notes/dead.md", leaf("docs/**"))
    check("matches no file" in notes_check(root).stdout, "dead glob flagged")
    (root / ".towel/notes/dead.md").unlink()

    # Other harnesses are a clean no-op.
    for harness in ("agy", "opencode"):
        other = project(harness)
        put(other, ".towel/notes/api.md", leaf("src/**"))
        r = notes_check(other, "--link")
        check(r.returncode == 0 and "Claude Code only" in r.stdout,
              f"{harness}: no-op: {r.stdout!r}")
        check(not (other / ".claude").exists(), f"{harness}: no .claude dir")

    if FAILS:
        for m in FAILS:
            print(f"FAIL {m}")
        return 1
    print(f"ok: notes link, {N[0]} checks passed")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
