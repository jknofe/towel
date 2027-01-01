#!/usr/bin/env python3
"""Dual-protocol tests for templates/hooks/reviewer_guard.py.

Run: python3 tests/test_reviewer_guard.py
"""
import json
import re
import subprocess
import sys
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO))
HOOK = REPO / "templates/hooks/reviewer_guard.py"

from agentgen import const, content  # noqa: E402

PASSED = [
    "git diff",
    "git diff --stat main..HEAD",
    "git show HEAD:README.md",
    "git log --oneline -5",
    "git status --short",
    "git -C .towel log -3",
    "grep -rn 'a && b' src",
    "rg todo",
    "cat README.md",
    "ls -la tests",
    "gh pr view 4",
    "gh pr diff 4",
    "gh pr checks 4",
    "gh run view 123",
    "git diff 2>&1",
    "git diff 2>/dev/null",
    "git diff | grep foo",
    "git diff && git log -1",
    "rtk git diff",
    "rtk proxy gh pr checks 4",
    "rtk --ultra-compact git log",
    "rtk read README.md",
    'rtk run "git log && git status"',
    "rtk grep -n x src",
]

BLOCKED = [
    "python3 -m unittest",
    "pytest -q",
    "make test",
    "npm test",
    "git commit -m x",
    "git push",
    "git checkout main",
    "git diff && git push",
    "git diff; rm -rf x",
    "git diff\nrm x",
    "git diff | sh",
    "git diff |& sh",
    "git diff --output=out.txt",
    "git -c core.pager=sh log",
    "cat a > b",
    "cat a >> b",
    "cat <<EOF",
    "echo $(rm x)",
    "grep x `rm y`",
    "rg --pre sh x",
    "gh pr merge 4",
    "gh pr create",
    "find . -delete",
    "sleep 1 &",
    "rtk python3 t.py",
    "rtk proxy python3 t.py",
    'rtk run "git log && python3 t.py"',
]

FAILS = []
N = [0]


def check(cond, msg):
    N[0] += 1
    if not cond:
        FAILS.append(msg)


def run(payload):
    return subprocess.run([sys.executable, str(HOOK)], input=payload,
                          capture_output=True, text=True)


def call_claude(command):
    return run(json.dumps({"tool_name": "Bash",
                           "tool_input": {"command": command}}))


def call_agy(name, args):
    return run(json.dumps({
        "hookEventName": "PreToolUse",
        "toolCall": {"name": name, "args": args},
    }))


def main():
    # Shell commands on Claude contract
    for c in PASSED:
        r = call_claude(c)
        check(r.returncode == 0, f"claude should pass: {c!r}: {r.stderr!r}")
    for c in BLOCKED:
        r = call_claude(c)
        check(r.returncode == 2 and "report what you could not check" in r.stderr
              and json.loads(r.stdout.splitlines()[0])["permissionDecision"] == "deny",
              f"claude should block: {c!r}: {r.returncode}")

    # Shell commands on AGY contract (always exit 0)
    for c in PASSED:
        r = call_agy("run_command", {"CommandLine": c})
        check(r.returncode == 0 and json.loads(r.stdout) == {},
              f"agy should pass: {c!r}: rc={r.returncode} out={r.stdout!r}")
    for c in BLOCKED:
        r = call_agy("run_command", {"CommandLine": c})
        data = json.loads(r.stdout) if r.stdout.strip() else {}
        check(r.returncode == 0 and data.get("decision") == "deny"
              and set(data.keys()) == {"decision", "reason"},
              f"agy should block: {c!r}: rc={r.returncode} out={r.stdout!r}")

    # Fails open on bad inputs.
    for payload in ("", "not json", "[]", "{}",
                    json.dumps({"tool_input": {"command": 4}}),
                    json.dumps({"tool_input": "git push"}),
                    json.dumps({"tool_input": {"command": "git diff 'x"}})):
        check(run(payload).returncode == 0, f"should fail open: {payload!r}")

    # Hook list synced with const.REVIEWER_SHELL.
    src = HOOK.read_text(encoding="utf-8")
    ns = {}
    exec(src.split("SEPARATORS")[0].split("import sys")[1], ns)
    check(ns["ALLOWED"] == const.REVIEWER_SHELL,
          "hook list equals const.REVIEWER_SHELL")

    # OpenCode declarative allowlist matches const.REVIEWER_SHELL.
    oc = content.render_opencode_reviewer()
    perm_lines = [ln.strip() for ln in oc.splitlines() if ln.strip().startswith("- { action:")]
    check(perm_lines[0] == '- { action: "*", resource: "*", effect: deny }',
          "opencode reviewer starts with default deny")
    rules = [ln.strip() for ln in oc.splitlines() if "action: shell" in ln]
    expected_rules = [
        r for c in const.REVIEWER_SHELL
        for r in (
            f'- {{ action: shell, resource: "{c}", effect: allow }}',
            f'- {{ action: shell, resource: "{c} *", effect: allow }}',
        )
    ]
    check(rules == expected_rules,
          "opencode reviewer allows only const.REVIEWER_SHELL (bare and with args)")
    allowed_actions = {re.search(r'action:\s*"?([^",}]+)', ln).group(1)
                       for ln in perm_lines if "effect: allow" in ln}
    check(allowed_actions == {"read", "glob", "grep", "external_directory", "shell"},
          f"opencode reviewer allowed actions: {allowed_actions}")

    # Claude frontmatter wiring.
    rv = content.render_reviewer_agent()
    check("BLOCKING:" in rv and "NOTE:" in rv
          and "VERDICT: PASS" in rv and "VERDICT: FIX" in rv,
          "reviewer emits BLOCKING/NOTE/VERDICT")
    check("reviewer_guard" not in content.render_settings_json(),
          "reviewer_guard not global in settings.json")

    # Worker subagent spawn guard (Claude + AGY).
    check(run(json.dumps({"tool_name": "Agent",
                          "tool_input": {"subagent_type": "reviewer"}})).returncode == 0,
          "claude worker spawning reviewer passes")
    for bad in ({"subagent_type": "worker"}, {"subagent_type": "Explore"},
                {}, {"subagent_type": "reviewer", "model": "haiku"}):
        r = run(json.dumps({"tool_name": "Agent", "tool_input": bad}))
        check(r.returncode == 2, f"claude worker blocked: {bad}")

    r = call_agy("invoke_subagent", {"TypeName": "reviewer", "Prompt": "check"})
    check(r.returncode == 0 and json.loads(r.stdout) == {},
          "agy worker spawning reviewer passes")
    # Matching configured reviewer model passes; mismatched model is denied.
    import tempfile
    with tempfile.TemporaryDirectory() as td:
        tdir = Path(td)
        (tdir / ".towel").mkdir()
        (tdir / ".towel/towel.json").write_text(json.dumps({
            "harness": "agy",
            "models": {"worker": "Gemini Helium (High)",
                       "reviewer": "Gemini Neon (High)"},
        }))
        r = run(json.dumps({
            "hookEventName": "PreToolUse",
            "cwd": str(tdir),
            "toolCall": {"name": "invoke_subagent",
                         "args": {"TypeName": "reviewer",
                                  "Model": "Gemini Neon (High)"}},
        }))
        check(r.returncode == 0 and json.loads(r.stdout) == {},
              f"agy matching configured reviewer model passes: {r.stdout!r}")
        for bad in ({"TypeName": "worker"}, {"TypeName": "self"}, {},
                    {"TypeName": "reviewer", "Model": "flash"}):
            r = run(json.dumps({
                "hookEventName": "PreToolUse",
                "cwd": str(tdir),
                "toolCall": {"name": "invoke_subagent", "args": bad},
            }))
            data = json.loads(r.stdout)
            check(r.returncode == 0 and data.get("decision") == "deny",
                  f"agy worker blocked: {bad}: {r.stdout!r}")

    if FAILS:
        for f in FAILS:
            print(f"FAIL {f}")
        return 1
    print(f"ok: reviewer guard (dual-protocol), {N[0]} checks passed")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
