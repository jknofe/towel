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
        ".towel/tools/tasks_list.py",
        ".towel/towel.json",
        ".agents/hooks.json",
        ".agents/hooks/git_guard.py",
        ".agents/hooks/towel_repo_clean.py",
        ".agents/hooks/notes_session.py",
        ".agents/hooks/reviewer_guard.py",
        ".agents/hooks/agy_model_hook.py",
        ".agents/hooks/agy_context_watch.py",
        ".agents/hooks/reviewer-hooks.json",
        ".agents/hooks/worker-hooks.json",
        ".agents/agents/reviewer.md",
        ".agents/agents/worker.md",
        ".agents/skills/towel/SKILL.md",
        ".agents/skills/towel-explore/SKILL.md",
        ".agents/skills/towel-review/SKILL.md",
        ".agents/skills/towel-task/SKILL.md",
    ]
    for rel in expected:
        check((root / rel).is_file(), f"missing {rel}")

    check(not (root / "CLAUDE.md").exists(), "agy emits no CLAUDE.md")
    check(not (root / ".claude").exists(), "agy emits no .claude/")
    check(not (root / ".opencode").exists(), "agy emits no .opencode/")

    # Skills have valid lowercase hyphenated name + description only.
    for sk in ("towel", "towel-explore", "towel-review", "towel-task"):
        fm = frontmatter((root / f".agents/skills/{sk}/SKILL.md").read_text())
        check(f"name: {sk}" in fm, f"{sk} skill has name")
        check("description:" in fm, f"{sk} skill has description")
        for forbidden in ("disable-model-invocation", "effort:", "allowed-tools:"):
            check(forbidden not in fm, f"{sk} lacks Claude key {forbidden}")

    # Agent frontmatter: exact AGY tools, NO `model:` line (pinned by hook), relative hooks path.
    for agent, required_tools in (
        ("reviewer", {"read_file", "run_command", "send_message"}),
        ("worker", VALID_AGY_TOOLS),
    ):
        ap = root / f".agents/agents/{agent}.md"
        fm = frontmatter(ap.read_text())
        check(f"name: {agent}" in fm, f"{agent}: name")
        check("model:" not in fm,
              f"{agent}: omits model: so agy_model_hook.py controls Model")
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
          and "PreInvocation" in towel_hooks and "Stop" in towel_hooks,
          "hooks.json has all 4 events")
    for h in (towel_hooks["SessionStart"] + towel_hooks["PreInvocation"]
              + towel_hooks["Stop"]):
        script = (hooks_path.parent / h["command"].split()[-1]).resolve()
        check(script.is_file(), f"workspace hook script exists: {script}")
    matchers = {g["matcher"] for g in towel_hooks["PreToolUse"]}
    check(matchers == {"run_command", "invoke_subagent"},
          f"PreToolUse matchers: {matchers}")
    for group in towel_hooks["PreToolUse"]:
        for h in group["hooks"]:
            script = (hooks_path.parent / h["command"].split()[-1]).resolve()
            check(script.is_file(), f"PreToolUse script exists: {script}")

    # Direct test of agy_model_hook.py overwrite contract.
    model_hook = root / ".agents/hooks/agy_model_hook.py"
    def invoke_hook(role, requested=None):
        args = {"TypeName": role, "Prompt": "x"}
        if requested:
            args["Model"] = requested
        res = subprocess.run(
            [sys.executable, str(model_hook)],
            input=json.dumps({
                "hookEventName": "PreToolUse",
                "cwd": str(root),
                "toolCall": {"name": "invoke_subagent", "args": args},
            }),
            capture_output=True, text=True,
        )
        return res.returncode, json.loads(res.stdout)

    rc, out = invoke_hook("reviewer")
    check(rc == 0 and out == {"decision": "allow",
                              "overwrite": {"Model": "Gemini Neon (High)"}},
          f"reviewer model hook: {rc} {out}")
    rc, out = invoke_hook("worker", "pro")
    check(rc == 0 and out == {"decision": "allow",
                              "overwrite": {"Model": "Gemini Helium (High)"}},
          f"worker model hook: {rc} {out}")
    rc, out = invoke_hook("research")
    check(rc == 0 and out == {}, f"builtin research untouched: {rc} {out}")

    # Stamp records harness=agy, version=20.0, towel_home, and default models dict.
    stamp = json.loads((root / ".towel/towel.json").read_text())
    check(stamp["harness"] == "agy" and stamp["framework_version"] == "20.0"
          and stamp["models"] == {"worker": "Gemini Helium (High)",
                                  "reviewer": "Gemini Neon (High)"}
          and (Path(stamp["towel_home"]) / "towel.py").is_file(),
          f"stamp: {stamp}")

    # When a role is set to inherit, agy_model_hook.py returns {}.
    stamp["models"]["reviewer"] = "inherit"
    (root / ".towel/towel.json").write_text(json.dumps(stamp, indent=2) + "\n")
    rc, out = invoke_hook("reviewer")
    check(rc == 0 and out == {}, f"inherit passes through: {rc} {out}")

    # Direct test of agy_context_watch.py (gating, threshold, debounce, reset).
    cw_hook = root / ".agents/hooks/agy_context_watch.py"
    art_dir = root / "artifacts"
    tr = root / "transcript.jsonl"
    def cw(inv_num, inp, cache=0):
        tr.write_text(json.dumps({"input_tokens": inp, "cache_read_tokens": cache}) + "\n")
        res = subprocess.run(
            [sys.executable, str(cw_hook)],
            input=json.dumps({
                "hookEventName": "PreInvocation",
                "invocationNum": inv_num,
                "conversationId": "conv-1",
                "transcriptPath": str(tr),
                "artifactDirectoryPath": str(art_dir),
            }),
            capture_output=True, text=True,
        )
        return res.returncode, json.loads(res.stdout)

    check(cw(1, 200000) == (0, {}), "context watch skips invocationNum != 0")
    check(cw(0, 100000) == (0, {}), "context watch silent below 150k")
    rc, out = cw(0, 60000, 100000)
    sm = out["injectSteps"][0]["systemMessage"]
    check(rc == 0 and "160k" in sm["systemMessage"]
          and "user_markdown" in sm["metadata"],
          f"context watch warns at 160k: {out}")
    check(cw(0, 170000) == (0, {}), "context watch debounces repeated warnings")
    check(cw(0, 40000) == (0, {}), "context watch resets below 150k")
    rc, out = cw(0, 155000)
    check(rc == 0 and "155k" in out["injectSteps"][0]["systemMessage"]["systemMessage"],
          f"context watch warns again after reset: {out}")

    if FAILS:
        for m in FAILS:
            print(f"FAIL {m}")
        return 1
    print(f"ok: agy scaffold, {N[0]} checks passed")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
