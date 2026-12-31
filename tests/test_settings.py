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

    # Preserve user's autoMemoryEnabled, env, permissions, and custom hooks on forced re-init.
    s["autoMemoryEnabled"] = True
    s["env"]["CLAUDE_AUTOCOMPACT_PCT_OVERRIDE"] = "55"
    s["env"]["MY_FLAG"] = "1"
    s["permissions"]["allow"].append("Bash(make lint:*)")
    s["permissions"]["allow"].append("Bash(python3 .ai/tools/foo.py:*)")
    s["permissions"]["deny"] = ["Bash(rm -rf /:*)"]
    s["hooks"]["Stop"].append({"hooks": [{"type": "command", "command": "make lint"}]})
    s["hooks"]["PostToolUse"] = [
        {"matcher": "Write", "hooks": [{"type": "command", "command": "echo post"}]}
    ]
    f.write_text(json.dumps(s, indent=2) + "\n", encoding="utf-8")
    init(root)
    init(root)
    s2 = json.loads(f.read_text(encoding="utf-8"))
    check(s2["autoMemoryEnabled"] is True, "re-init keeps user's True")
    check(s2["env"] == {"CLAUDE_AUTOCOMPACT_PCT_OVERRIDE": "55", "MY_FLAG": "1"},
          f"re-init keeps user env: {s2.get('env')}")
    check(s2["permissions"]["allow"].count("Bash(make lint:*)") == 1,
          f"re-init preserves custom allow once: {s2['permissions']['allow']}")
    check("Bash(python3 .ai/tools/foo.py:*)" not in s2["permissions"]["allow"],
          f"re-init drops legacy .ai/ allow: {s2['permissions']['allow']}")
    check(s2["permissions"].get("deny") == ["Bash(rm -rf /:*)"],
          f"re-init preserves permissions.deny: {s2['permissions']}")
    stop_cmds = [
        h["command"]
        for g in s2["hooks"]["Stop"]
        for h in g.get("hooks", [])
    ]
    check(stop_cmds.count("make lint") == 1,
          f"re-init preserves custom Stop hook once: {stop_cmds}")
    check(sum("towel_repo_clean.py" in c for c in stop_cmds) == 1,
          f"re-init keeps single towel Stop hook: {stop_cmds}")
    check(s2["hooks"].get("PostToolUse") == [
        {"matcher": "Write", "hooks": [{"type": "command", "command": "echo post"}]}
    ], f"re-init preserves custom PostToolUse event: {s2['hooks'].get('PostToolUse')}")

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
