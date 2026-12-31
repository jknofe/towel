#!/usr/bin/env python3
"""Tests for the Antigravity (agy) scaffold layout and frontmatter.

Run: python3 tests/test_agy.py
"""
import json
import re
import subprocess
import sys
import tempfile
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent
TOWEL = REPO / "towel.py"

VALID_AGY_TOOLS = {
    "read_file", "edit_file", "write_file",
    "run_command", "invoke_subagent", "send_message",
}

FAILS = []
N = [0]


def check(cond, msg):
    N[0] += 1
    if not cond:
        FAILS.append(msg)


def frontmatter(text):
    assert text.startswith("---\n")
    end = text.index("\n---\n", 3)
    return text[4:end]


def main():
    root = Path(tempfile.mkdtemp())
    subprocess.run(["git", "init", "-q"], cwd=root, check=True)
    r = subprocess.run(
        [sys.executable, str(TOWEL), "--name", "demo", "--desc", "desc",
         "--harness", "agy", "-y"],
        cwd=root, capture_output=True, text=True,
    )
    check(r.returncode == 0, f"scaffold exit 0: {r.stderr}")

    expected = [
        "AGENTS.md",
        ".towel/notes.md",
        ".towel/tools/probe.py",
        ".towel/tools/notes_check.py",
        ".towel/towel.json",
        ".agents/hooks.json",
        ".agents/hooks/git_guard.py",
        ".agents/hooks/towel_repo_clean.py",
        ".agents/hooks/notes_session.py",
        ".agents/hooks/reviewer_guard.py",
        ".agents/hooks/reviewer-hooks.json",
        ".agents/hooks/worker-hooks.json",
        ".agents/agents/reviewer.md",
        ".agents/agents/worker.md",
        ".agents/skills/explore/SKILL.md",
        ".agents/skills/review/SKILL.md",
    ]
    for rel in expected:
        check((root / rel).is_file(), f"missing {rel}")

    check(not (root / "CLAUDE.md").exists(), "agy emits no CLAUDE.md")
    check(not (root / ".claude").exists(), "agy emits no .claude/")
    check(not (root / ".opencode").exists(), "agy emits no .opencode/")

    # Skills have valid lowercase hyphenated name + description only.
    for sk in ("explore", "review"):
        fm = frontmatter((root / f".agents/skills/{sk}/SKILL.md").read_text())
        check(f"name: {sk}" in fm, f"{sk} skill has name")
        check("description:" in fm, f"{sk} skill has description")
        for forbidden in ("disable-model-invocation", "effort:", "allowed-tools:"):
            check(forbidden not in fm, f"{sk} lacks Claude key {forbidden}")

    # Agent frontmatter: exact AGY tools, model tiers, relative hooks path.
    for agent, model, required_tools in (
        ("reviewer", "pro", {"read_file", "run_command", "send_message"}),
        ("worker", "flash", VALID_AGY_TOOLS),
    ):
        ap = root / f".agents/agents/{agent}.md"
        fm = frontmatter(ap.read_text())
        check(f"name: {agent}" in fm, f"{agent}: name")
        check(f"model: {model}" in fm, f"{agent}: default model {model}")
        check("subagent: true" in fm and "mainAgent: false" in fm,
              f"{agent}: subagent true, mainAgent false")
        tools = set(re.findall(r"^\s*-\s*([a-z_]+)\s*$", fm.split("tools:")[1].split("hooks:")[0], re.M))
        check(tools == required_tools, f"{agent} tools mismatch: {tools}")
        check(tools <= VALID_AGY_TOOLS, f"{agent} has only valid AGY tools")
        check("maxTurns" not in fm and "steps:" not in fm,
              f"{agent}: no Claude/OpenCode turn-limit keys")
        hm = re.search(r'hooks:\s*\n\s*-\s*"([^"]+)"', fm)
        check(hm is not None, f"{agent}: has hooks list")
        if hm:
            hpath = (ap.parent / hm.group(1)).resolve()
            check(hpath.is_file(), f"{agent}: hook path resolves: {hpath}")
            hdata = json.loads(hpath.read_text())
            for spec in hdata.values():
                for group in spec.get("PreToolUse", []):
                    for h in group.get("hooks", []):
                        cmd = h["command"].split()
                        script = (hpath.parent / cmd[-1]).resolve()
                        check(script.is_file(), f"{agent}: hook script exists: {script}")

    # Workspace hooks.json resolves scripts relative to .agents/.
    hooks_path = root / ".agents/hooks.json"
    hooks = json.loads(hooks_path.read_text())
    towel_hooks = hooks["towel"]
    check("SessionStart" in towel_hooks and "PreToolUse" in towel_hooks
          and "Stop" in towel_hooks, "hooks.json has all 3 events")
    for h in towel_hooks["SessionStart"] + towel_hooks["Stop"]:
        script = (hooks_path.parent / h["command"].split()[-1]).resolve()
        check(script.is_file(), f"workspace hook script exists: {script}")
    for group in towel_hooks["PreToolUse"]:
        check(group["matcher"] == "run_command", "PreToolUse matcher is run_command")
        for h in group["hooks"]:
            script = (hooks_path.parent / h["command"].split()[-1]).resolve()
            check(script.is_file(), f"PreToolUse script exists: {script}")

    # Stamp records harness=agy and version=20.0.
    stamp = json.loads((root / ".towel/towel.json").read_text())
    check(stamp["harness"] == "agy" and stamp["framework_version"] == "20.0",
          f"stamp: {stamp}")

    if FAILS:
        for m in FAILS:
            print(f"FAIL {m}")
        return 1
    print(f"ok: agy scaffold, {N[0]} checks passed")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
