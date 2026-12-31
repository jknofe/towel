#!/usr/bin/env python3
"""Tests for `.opencode/opencode.json` generation, merging, and v15.x migration.

Run: python3 tests/test_opencode_config.py
"""
import json
import subprocess
import sys
import tempfile
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent
TOWEL = REPO / "towel.py"

FAILS = []
N = [0]


def check(cond, msg):
    N[0] += 1
    if not cond:
        FAILS.append(msg)


def init(root, harness="opencode"):
    return subprocess.run(
        [sys.executable, str(TOWEL), "--name", "p", "--desc", "d",
         "--harness", harness, "-y"],
        cwd=root, capture_output=True, text=True,
    )


def main():
    root = Path(tempfile.mkdtemp())
    subprocess.run(["git", "init", "-q"], cwd=root, check=True)
    init(root)
    f = root / ".opencode/opencode.json"
    d = json.loads(f.read_text(encoding="utf-8"))
    check(d.get("instructions") == [".towel/notes.md"],
          f"fresh instructions: {d.get('instructions')}")
    check(d.get("experimental") == {"subagent_depth": 2},
          f"fresh experimental: {d.get('experimental')}")
    check(d.get("compaction") == {"auto": True, "background": False, "keep": {"tokens": 10000}},
          f"fresh compaction defaults: {d.get('compaction')}")
    check(d.get("permissions"), "fresh permissions present")

    # Migrate legacy .ai/notes.md in instructions, preserve order + custom keys.
    d["instructions"] = ["docs/a.md", ".ai/notes.md", "z/*.md"]
    d["model"] = "openai/gpt-5.4"
    d["provider"] = {"custom": {}}
    d["compaction"] = {"auto": False, "background": False, "keep": {"tokens": 0}}
    d["experimental"] = {"todo": True, "subagent_depth": 1}
    f.write_text(json.dumps(d), encoding="utf-8")
    init(root)
    d2 = json.loads(f.read_text(encoding="utf-8"))
    check(d2["instructions"] == ["docs/a.md", ".towel/notes.md", "z/*.md"],
          f"remapped in order: {d2['instructions']}")
    check(d2.get("model") == "openai/gpt-5.4" and "provider" in d2,
          "user model and provider preserved")
    check(d2.get("compaction") == {"auto": True, "background": False, "keep": {"tokens": 10000}},
          f"legacy 15.4 compaction replaced with v20 default: {d2.get('compaction')}")
    check(d2["experimental"] == {"todo": True, "subagent_depth": 2},
          f"experimental preserved and depth raised: {d2['experimental']}")

    # Deduplicate when both .ai/notes.md and .towel/notes.md appear.
    d2["instructions"] = [".ai/notes.md", ".towel/notes.md", "docs/b.md"]
    f.write_text(json.dumps(d2), encoding="utf-8")
    init(root)
    d3 = json.loads(f.read_text(encoding="utf-8"))
    check(d3["instructions"] == [".towel/notes.md", "docs/b.md"],
          f"deduplicated: {d3['instructions']}")

    # Custom user compaction policy survives intact.
    d3["compaction"] = {"auto": True, "buffer": "25%", "keep": {"tokens": 2048}}
    f.write_text(json.dumps(d3), encoding="utf-8")
    init(root)
    d4 = json.loads(f.read_text(encoding="utf-8"))
    check(d4.get("compaction") == {"auto": True, "buffer": "25%", "keep": {"tokens": 2048}},
          f"custom compaction kept: {d4.get('compaction')}")

    # Other harnesses have no opencode.json.
    for h in ("agy", "claude"):
        other = Path(tempfile.mkdtemp())
        subprocess.run(["git", "init", "-q"], cwd=other, check=True)
        init(other, harness=h)
        check(not (other / ".opencode/opencode.json").exists(),
              f"{h}: no opencode.json")

    if FAILS:
        for m in FAILS:
            print(f"FAIL {m}")
        return 1
    print(f"ok: opencode config, {N[0]} checks passed")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
