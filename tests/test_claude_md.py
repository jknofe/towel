#!/usr/bin/env python3
"""Tests for `CLAUDE.md` `@AGENTS.md` import handling on Claude Code.

Run: python3 tests/test_claude_md.py
"""
import json
import subprocess
import sys
import tempfile
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent
TOWEL = REPO / "towel.py"
sys.path.insert(0, str(REPO))
from agentgen.scaffold import has_agents_import  # noqa: E402

FAILS = []
N = [0]


def check(cond, msg):
    N[0] += 1
    if not cond:
        FAILS.append(msg)


def project():
    root = Path(tempfile.mkdtemp())
    subprocess.run(["git", "init", "-q"], cwd=root, check=True)
    return root


def init(root, harness="claude"):
    return subprocess.run(
        [sys.executable, str(TOWEL), "--name", "p", "--desc", "d",
         "--harness", harness, "-y"],
        cwd=root, capture_output=True, text=True,
    )


def main():
    root = project()
    check(init(root).returncode == 0, "init works")
    cm = root / "CLAUDE.md"
    check(cm.read_text(encoding="utf-8") == "@AGENTS.md\n", "created single line")

    kept = "@AGENTS.md\n\n## Claude Code\nUse plan mode.\n"
    cm.write_text(kept, encoding="utf-8")
    init(root)
    check(cm.read_text(encoding="utf-8") == kept, "with import untouched")

    cm.write_text("# Rules\nBe brief.", encoding="utf-8")
    init(root)
    check(cm.read_text(encoding="utf-8") == "# Rules\nBe brief.\n@AGENTS.md\n",
          "appended when missing")

    for text, want in (
        ("@AGENTS.md", True), ("see @AGENTS.md here", True),
        ("`@AGENTS.md`", False), ("```\n@AGENTS.md\n```\n", False),
        ("Read AGENTS.md", False), ("@docs/AGENTS.md", False), ("", False),
    ):
        check(has_agents_import(text) == want, f"import({text!r}) == {want}")

    stamp = json.loads((root / ".towel/towel.json").read_text())
    check("CLAUDE.md" not in stamp["framework_files"], "CLAUDE.md not recorded")

    cm.write_text("# mine\n@AGENTS.md\n", encoding="utf-8")
    init(root, harness="agy")
    check(cm.read_text(encoding="utf-8") == "# mine\n@AGENTS.md\n",
          "switch away leaves user's CLAUDE.md")

    for harness in ("agy", "opencode"):
        other = project()
        init(other, harness=harness)
        check(not (other / "CLAUDE.md").exists(), f"{harness}: no CLAUDE.md")

    if FAILS:
        for m in FAILS:
            print(f"FAIL {m}")
        return 1
    print(f"ok: CLAUDE.md import, {N[0]} checks passed")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
