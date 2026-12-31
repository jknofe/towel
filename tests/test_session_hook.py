#!/usr/bin/env python3
"""Dual-protocol tests for templates/hooks/notes_session.py (AGY + Claude).

Run: python3 tests/test_session_hook.py
"""
import json
import subprocess
import sys
import tempfile
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent
TOWEL = REPO / "towel.py"
sys.path.insert(0, str(REPO))
from agentgen import content  # noqa: E402

FAILS = []
N = [0]


def check(cond, msg):
    N[0] += 1
    if not cond:
        FAILS.append(msg)


def project():
    root = Path(tempfile.mkdtemp())
    subprocess.run(["git", "init", "-q"], cwd=root, check=True)
    (root / ".claude/hooks").mkdir(parents=True)
    (root / ".claude/hooks/notes_session.py").write_text(
        content.render_hook_notes_session(), encoding="utf-8")
    tool = root / ".towel/tools/notes_check.py"
    tool.parent.mkdir(parents=True)
    tool.write_text(content.render_tool_notes_check(), encoding="utf-8")
    return root


def hook(root, payload, raw=None):
    data = raw if raw is not None else json.dumps(payload)
    return subprocess.run(
        [sys.executable, str(root / ".claude/hooks/notes_session.py")],
        input=data, capture_output=True, text=True, cwd="/",
    )


def main():
    root = project()
    notes = root / ".towel/notes.md"
    start_claude = {"hook_event_name": "SessionStart", "source": "startup",
                    "cwd": str(root)}
    start_agy = {"hookEventName": "SessionStart", "conversationId": "c1",
                 "workspacePaths": [str(root)]}

    # Empty / stub silent on both protocols.
    r = hook(root, start_claude)
    check(r.returncode == 0 and r.stdout == "", "claude no hub: silent")
    r = hook(root, start_agy)
    check(r.returncode == 0 and json.loads(r.stdout) == {}, "agy no hub: {}")

    notes.write_text(content.render_notes_stub(), encoding="utf-8")
    check(hook(root, start_claude).stdout == "", "claude stub: silent")
    check(json.loads(hook(root, start_agy).stdout) == {}, "agy stub: {}")

    # Populated hub injected cleanly.
    notes.write_text(content.render_notes_stub() + "- db before app\n",
                     encoding="utf-8")
    r = hook(root, start_claude)
    check(r.returncode == 0 and "- db before app" in r.stdout
          and r.stdout.startswith("Project notes, `.towel/notes.md`")
          and "Running memory" not in r.stdout,
          f"claude hub: {r.stdout!r}")
    r = hook(root, start_agy)
    data = json.loads(r.stdout)
    injected = data["injectSteps"][0]["systemMessage"]["systemMessage"]
    check(r.returncode == 0 and "- db before app" in injected
          and injected.startswith("Project notes, `.towel/notes.md`")
          and set(data.keys()) == {"injectSteps"},
          f"agy hub: {r.stdout!r}")

    # Worker skipped on Claude.
    check(hook(root, {**start_claude, "agent_type": "worker"}).stdout == "",
          "claude worker gets nothing")

    # Fail open on broken tool.
    tool = root / ".towel/tools/notes_check.py"
    tool.write_text("def broken(:\n", encoding="utf-8")
    r = hook(root, start_claude)
    check(r.returncode == 0 and r.stdout == "", "claude broken tool fail-open")
    r = hook(root, start_agy)
    check(r.returncode == 0 and json.loads(r.stdout) == {},
          "agy broken tool fail-open")

    # End-to-end scaffold wiring across all 3 harnesses.
    for harness in ("agy", "opencode", "claude"):
        d = Path(tempfile.mkdtemp())
        subprocess.run(["git", "init", "-q"], cwd=d, check=True)
        subprocess.run([sys.executable, str(TOWEL), "--name", "p",
                        "--desc", "d", "--harness", harness, "-y"],
                       cwd=d, capture_output=True, text=True)
        if harness == "claude":
            s = json.loads((d / ".claude/settings.json").read_text())
            check("SessionStart" in s["hooks"], "claude wires SessionStart")
        elif harness == "agy":
            h = json.loads((d / ".agents/hooks.json").read_text())
            check("SessionStart" in h["towel"], "agy wires SessionStart")
        else:
            c = json.loads((d / ".opencode/opencode.json").read_text())
            check(c["instructions"] == [".towel/notes.md"],
                  "opencode loads .towel/notes.md via instructions")

    if FAILS:
        for f in FAILS:
            print(f"FAIL {f}")
        return 1
    print(f"ok: session hook (dual-protocol), {N[0]} checks passed")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
