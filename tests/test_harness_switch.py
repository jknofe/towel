#!/usr/bin/env python3
"""Tests for harness switching and v15.7 `.ai/` -> v20.0 `.towel/` migration.

Run: python3 tests/test_harness_switch.py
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


def run_towel(root, *args):
    return subprocess.run(
        [sys.executable, str(TOWEL), *args],
        cwd=root, stdin=subprocess.DEVNULL, capture_output=True, text=True,
    )


def make_legacy_v15(root):
    subprocess.run(["git", "init", "-q", "-b", "main"], cwd=root, check=True)
    # Build a realistic v15.7 OpenCode scaffold with git history inside .ai/.
    (root / ".ai/agent/tools").mkdir(parents=True)
    (root / ".ai/agent/task").mkdir(parents=True)
    (root / ".ai/notes").mkdir(parents=True)
    (root / ".ai/tasks/my-task").mkdir(parents=True)
    (root / ".opencode/commands").mkdir(parents=True)
    (root / ".opencode/agents").mkdir(parents=True)
    (root / ".opencode/hooks").mkdir(parents=True)
    (root / ".opencode/plugins").mkdir(parents=True)

    (root / ".ai/notes.md").write_text("# Project Notes\n- sentinel: towel-42\n")
    (root / ".ai/notes/leaf.md").write_text("# Leaf\n- detail\n")
    (root / ".ai/tasks/my-task/task.md").write_text("# My Task\n- [x] done\n")
    (root / ".ai/agent/tools/tasks.py").write_text("# old tasks\n")
    (root / ".ai/agent/task/create.md").write_text("# old create\n")
    (root / ".opencode/commands/task.md").write_text("# old task cmd\n")
    (root / ".opencode/agents/updater.md").write_text("# old updater\n")
    (root / ".opencode/hooks/ai_repo_clean.py").write_text("# old hook\n")
    (root / ".opencode/hooks/check_gate.py").write_text("# user custom hook\n")
    (root / ".opencode/plugins/llm-agent.js").write_text("// old plugin\n")
    (root / ".opencode/opencode.json").write_text(json.dumps({
        "instructions": ["docs/custom.md", ".ai/notes.md"],
        "model": "openai/gpt-5.4",
        "compaction": {"auto": True, "background": False, "keep": {"tokens": 10000}},
        "experimental": {"subagent_depth": 2},
    }))
    (root / "AGENTS.md").write_text(
        "# Agent: demo\n\n"
        "<!-- BEGIN GENERATED:project-context "
        "(source: /explore, requirements only, max 300 tokens) -->\n"
        "- test: pytest -q\n"
        "<!-- END GENERATED:project-context -->\n"
    )
    stamp = {
        "framework_version": "15.7",
        "harness": "opencode",
        "project": "demo",
        "description": "demo app",
        "framework_files": [
            ".ai/agent/framework.json",
            ".ai/agent/tools/tasks.py",
            ".ai/agent/task/create.md",
            ".opencode/commands/task.md",
            ".opencode/agents/updater.md",
            ".opencode/hooks/ai_repo_clean.py",
            ".opencode/plugins/llm-agent.js",
            ".opencode/opencode.json",
            "AGENTS.md",
        ],
    }
    (root / ".ai/agent/framework.json").write_text(json.dumps(stamp))
    subprocess.run(["git", "-C", str(root / ".ai"), "init", "-q"], check=True)
    subprocess.run(["git", "-C", str(root / ".ai"), "add", "-A"], check=True)
    subprocess.run(
        ["git", "-C", str(root / ".ai"),
         "-c", "user.name=t", "-c", "user.email=t@t",
         "commit", "-q", "-m", "v15 init"], check=True,
    )
    subprocess.run(["git", "-C", str(root / ".ai"),
                    "-c", "user.name=t", "-c", "user.email=t@t",
                    "commit", "-q", "--allow-empty", "-m", "v15 second"], check=True)


def main():
    # 1. Same-harness upgrade: v15.7 opencode (.ai/) -> v20.0 opencode (.towel/).
    oc = Path(tempfile.mkdtemp())
    make_legacy_v15(oc)
    r = run_towel(oc, "--harness", "opencode", "-y")
    check(r.returncode == 0, f"oc upgrade exit 0: {r.stderr}")
    check(not (oc / ".ai").exists() and (oc / ".towel/.git").is_dir(),
          "oc: .ai moved to .towel with .git")
    cnt = subprocess.run(["git", "-C", str(oc / ".towel"), "rev-list", "--count", "HEAD"],
                         capture_output=True, text=True).stdout.strip()
    check(int(cnt) >= 2, f"oc: git history preserved ({cnt} commits)")
    check("sentinel: towel-42" in (oc / ".towel/notes.md").read_text(),
          "oc: notes.md preserved")
    check((oc / ".towel/notes/leaf.md").is_file(), "oc: leaf preserved")
    check((oc / ".towel/tasks/my-task/task.md").is_file(), "oc: tasks preserved")
    check("- test: pytest -q" in (oc / "AGENTS.md").read_text(),
          "oc: GENERATED section preserved")
    check(not (oc / ".opencode/commands/task.md").exists(),
          "oc: retired task.md moved out")
    check((oc / ".towel/.upgrade-backup/15.7/.opencode/commands/task.md").is_file(),
          "oc: retired task.md backed up")
    check((oc / ".towel/.upgrade-backup/15.7/.towel/agent/tools/tasks.py").is_file(),
          "oc: retired tasks.py backed up")
    check((oc / ".opencode/hooks/check_gate.py").is_file(),
          "oc: user custom hook untouched")
    oc_cfg = json.loads((oc / ".opencode/opencode.json").read_text())
    check(oc_cfg["instructions"] == ["docs/custom.md", ".towel/notes.md"]
          and oc_cfg.get("model") == "openai/gpt-5.4"
          and oc_cfg.get("compaction") == {"auto": True, "background": False, "keep": {"tokens": 10000}},
          f"oc: opencode.json migrated cleanly: {oc_cfg}")

    # 2. Cross-harness migration: v15.7 opencode (.ai/) -> v20.0 agy (.towel/).
    agy = Path(tempfile.mkdtemp())
    make_legacy_v15(agy)
    r = run_towel(agy, "--harness", "agy", "-y")
    check(r.returncode == 0, f"agy switch exit 0: {r.stderr}")
    check(not (agy / ".ai").exists() and (agy / ".agents/hooks.json").is_file(),
          "agy: migrated and .agents created")
    check("sentinel: towel-42" in (agy / ".towel/notes.md").read_text(),
          "agy: notes preserved")
    check("- test: pytest -q" in (agy / "AGENTS.md").read_text(),
          "agy: GENERATED section preserved")
    check((agy / ".towel/.harness-backup/opencode/.opencode/opencode.json").is_file(),
          "agy: old opencode files backed up")
    check((agy / ".opencode/hooks/check_gate.py").is_file(),
          "agy: user custom hook untouched")
    check(".towel/" in (agy / ".gitignore").read_text().splitlines(),
          "agy: .gitignore updated with .towel/")

    # 3. Switch agy -> claude -> opencode.
    r = run_towel(agy, "--harness", "claude", "-y")
    check(r.returncode == 0 and (agy / ".claude/settings.json").is_file()
          and (agy / "CLAUDE.md").is_file()
          and not (agy / ".agents/hooks.json").exists(),
          f"agy -> claude switch clean: {r.stderr}")

    r = run_towel(agy, "--harness", "opencode", "-y")
    check(r.returncode == 0 and (agy / ".opencode/plugins/towel.js").is_file()
          and not (agy / ".claude/settings.json").exists(),
          f"claude -> opencode switch clean: {r.stderr}")

    if FAILS:
        for m in FAILS:
            print(f"FAIL {m}")
        return 1
    print(f"ok: harness switch & v15.7 migration, {N[0]} checks passed")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
