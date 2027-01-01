#!/usr/bin/env python3
"""Tests for `.towel/tools/notes_check.py`.

Run: python3 tests/test_notes.py
"""
import os
import subprocess
import sys
import tempfile
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO))
from agentgen import content  # noqa: E402

FAILS = []
N = [0]
FLAG = "❗"


def check(cond, msg):
    N[0] += 1
    if not cond:
        FAILS.append(msg)


def project():
    root = Path(tempfile.mkdtemp())
    subprocess.run(["git", "init", "-q"], cwd=root, check=True)
    tool = root / ".towel/tools/notes_check.py"
    tool.parent.mkdir(parents=True)
    tool.write_text(content.render_tool_notes_check(), encoding="utf-8")
    (root / ".gitignore").write_text("build/\n.towel/\n", encoding="utf-8")
    return root


def run(root, *args):
    return subprocess.run(
        [sys.executable, str(root / ".towel/tools/notes_check.py"), *args],
        capture_output=True, text=True,
    )


def put(root, rel, text):
    p = root / rel
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(text, encoding="utf-8")


def main():
    root = project()
    put(root, "src/app/main.py", "x\n")
    put(root, "docs/guide.md", "x\n")
    put(root, ".towel/notes.md",
        "# Project Notes\n"
        "- deploy order: db first, see `docs/guide.md`\n"
        "- entry is `src/app/main.py:12`, tail `app/main.py` and `main.py`\n"
        "- [infra](notes/infra.md) - hosts\n")
    put(root, ".towel/notes/infra.md", "hosts in `docs/guide.md`\n")
    r = run(root)
    check(r.returncode == 0 and r.stdout == "", f"clean notes: {r.returncode} {r.stdout!r}")

    # Quiet cases.
    put(root, ".towel/notes.md",
        "# Project Notes\n[infra](notes/infra.md)\n"
        "- bare `setup.py`, glob `src/*.py`, placeholder `notes/<topic>.md`\n"
        "- url `https://example.com/a/b.html`, dots `.../x.md`, sibling `../o/x.md`\n"
        "- planned: `src/later/new.py` is not there yet\n"
        "- built `build/out/app.bin`, words `read/write`\n"
        "```\ncat `gone/in/fence.md`\n```\n"
        "<!-- `gone/in/comment.md` -->\n")
    r = run(root)
    check(r.returncode == 0 and r.stdout == "", f"quiet cases: {r.stdout!r}")

    # Flags.
    put(root, ".towel/notes.md",
        "# Project Notes\n- see `src/gone/old.py` and `docs/gone.md`\n"
        "- [x](notes/dead.md)\n- [infra](notes/infra.md)\n")
    put(root, ".towel/notes/loose.md", "no link\n")
    put(root, ".towel/notes/infra.md", "see `ops/runbook.md`\n")
    r = run(root)
    out = r.stdout
    check(r.returncode == 1, f"flags exit 1: {r.returncode}")
    check("notes.md: cites `src/gone/old.py`, `docs/gone.md`" in out, out)
    check("notes.md: links `notes/dead.md`" in out, out)
    check("notes/loose.md: no line of notes.md links it" in out, out)
    check("notes/infra.md: cites `ops/runbook.md`" in out, out)

    # Size caps.
    for leaf in (root / ".towel/notes").glob("*.md"):
        leaf.unlink()
    put(root, ".towel/notes.md", "\n".join(["- a"] * 100) + "\n")
    check(run(root).stdout == "", "100 lines ok")
    put(root, ".towel/notes.md", "\n".join(["- a"] * 101) + "\n")
    check("101 lines (cap 100)" in run(root).stdout, "101 lines flagged")
    put(root, ".towel/notes.md", "- " + "w" * 8100 + "\n")
    check("bytes (cap 8000)" in run(root).stdout, "byte cap flagged")

    # Binary and missing hub.
    (root / ".towel/notes.md").write_bytes(b"\x00\x01bin")
    check("not text" in run(root).stdout, "binary hub flagged cleanly")
    (root / ".towel/notes.md").unlink()
    check(run(root).returncode == 0 and run(root).stdout == "", "missing hub silent")

    # --session
    stub = content.render_notes_stub()
    put(root, ".towel/notes.md", stub)
    r = run(root, "--session")
    check(r.returncode == 0 and r.stdout == "", "stub silent in --session")
    put(root, ".towel/notes.md", stub + "- db first\n")
    r = run(root, "--session")
    check(r.returncode == 0 and ".towel/notes.md" in r.stdout.splitlines()[0]
          and "- db first" in r.stdout and "<!--" not in r.stdout, r.stdout)

    big = "# Project Notes\n" + "".join(f"- line {i}\n" for i in range(150))
    put(root, ".towel/notes.md", big)
    r = run(root, "--session")
    check("cut after 100 of 151 lines" in r.stdout
          and "notes.md: 151 lines" not in r.stdout, r.stdout)

    many = "# Project Notes\n- " + " ".join(f"`a{i}/x.md`" for i in range(4)) + "\n"
    many += "".join(f"- [l{i}](notes/l{i}.md)\n" for i in range(5))
    put(root, ".towel/notes.md", many)
    put(root, ".towel/notes/o1.md", "x\n")
    put(root, ".towel/notes/o2.md", "x\n")
    r = run(root, "--session")
    flags = [ln for ln in r.stdout.splitlines() if ln.startswith("- ") and FLAG in ln]
    check(len(flags) == 3 and "... and" in r.stdout, r.stdout)

    if FAILS:
        for m in FAILS:
            print(f"FAIL {m}")
        return 1
    print(f"ok: notes check, {N[0]} checks passed")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
