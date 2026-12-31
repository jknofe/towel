#!/usr/bin/env python3
"""Tests for `.claude/settings.json` generation and `autoMemoryEnabled`.

Run: python3 tests/test_settings.py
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


def init(root, harness="claude", yes=True):
    cmd = [sys.executable, str(TOWEL), "--name", "p", "--desc", "d",
           "--harness", harness]
    if yes:
        cmd.append("-y")
    return subprocess.run(cmd, cwd=root, capture_output=True, text=True,
                          input="n\n")


def main():
    root = Path(tempfile.mkdtemp())
    subprocess.run(["git", "init", "-q"], cwd=root, check=True)
    init(root)
    f = root / ".claude/settings.json"
    s = json.loads(f.read_text(encoding="utf-8"))
    check(s.get("autoMemoryEnabled") is False, "default autoMemoryEnabled is False")
    check(s.get("env") == {"CLAUDE_AUTOCOMPACT_PCT_OVERRIDE": "40"},
          f"default env override: {s.get('env')}")
    check({"PreToolUse", "Stop", "PreCompact", "SessionStart"} == set(s["hooks"].keys()),
          f"claude hooks: {list(s['hooks'].keys())}")
    check("towel_repo_clean.py" in json.dumps(s["hooks"]["Stop"]),
          "Stop hook uses towel_repo_clean.py")
    check("notes_check.py" in json.dumps(s["permissions"]["allow"]),
          "allowlist uses notes_check.py")

    # Preserve user's autoMemoryEnabled=True and env overrides on forced re-init.
    s["autoMemoryEnabled"] = True
    s["env"]["CLAUDE_AUTOCOMPACT_PCT_OVERRIDE"] = "55"
    s["env"]["MY_FLAG"] = "1"
    s["permissions"]["allow"].append("Bash(make lint:*)")
    f.write_text(json.dumps(s, indent=2) + "\n", encoding="utf-8")
    init(root)
    s2 = json.loads(f.read_text(encoding="utf-8"))
    check(s2["autoMemoryEnabled"] is True, "re-init keeps user's True")
    check(s2["env"] == {"CLAUDE_AUTOCOMPACT_PCT_OVERRIDE": "55", "MY_FLAG": "1"},
          f"re-init keeps user env: {s2.get('env')}")
    check("Bash(make lint:*)" not in s2["permissions"]["allow"],
          "re-init regenerates permissions")

    # Broken / non-boolean autoMemoryEnabled resets to False.
    f.write_text('{"autoMemoryEnabled": "yes"}', encoding="utf-8")
    init(root)
    check(json.loads(f.read_text())["autoMemoryEnabled"] is False,
          "non-boolean reset to False")
    f.write_text("{not json", encoding="utf-8")
    init(root)
    check(json.loads(f.read_text())["autoMemoryEnabled"] is False,
          "corrupt JSON regenerated")

    # Other harnesses have no autoMemoryEnabled.
    for harness in ("agy", "opencode"):
        other = Path(tempfile.mkdtemp())
        subprocess.run(["git", "init", "-q"], cwd=other, check=True)
        init(other, harness)
        text = "".join(p.read_text(encoding="utf-8", errors="ignore")
                       for p in other.rglob("*.json")
                       if ".towel" not in p.parts)
        check("autoMemoryEnabled" not in text, f"{harness}: no autoMemoryEnabled")

    if FAILS:
        for m in FAILS:
            print(f"FAIL {m}")
        return 1
    print(f"ok: settings, {N[0]} checks passed")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
