#!/usr/bin/env python3
"""Dual-protocol tests for templates/hooks/git_guard.py (AGY + Claude/OpenCode).

Run: python3 tests/test_git_guard.py
"""
import json
import subprocess
import sys
import tempfile
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent
HOOK = REPO / "templates/hooks/git_guard.py"

BLOCKED = {
    "plain": [
        "gh pr merge 4",
        "git merge feature",
        "git push origin main",
        "git push",
        'git commit -m "x\n\nCo-Authored-By: a <b@c>"',
    ],
    "proxied": [
        "rtk gh pr merge 4",
        "rtk proxy gh pr merge 4",
        "rtk --ultra-compact gh pr merge 4",
        "rtk git merge feature",
        "rtk proxy git merge feature",
        'rtk run "git merge feature"',
        'rtk run -c "cd . && gh pr merge 4"',
        "rtk git push origin main",
        'rtk proxy git commit -m "x Co-Authored-By: a <b@c>"',
    ],
}

PASSED = [
    "git log --oneline",
    "git push origin feature",
    "gh pr view 4",
    "rtk git log --oneline",
    "rtk git push origin feature",
    "rtk grep -n git src",
    "rtk read gh.md",
    'rtk run "git log; git status"',
    'rtk git commit -m "docs: explain rtk run"',
    "rtk",
]

failures = []
checks = 0


def check(cond, msg):
    global checks
    checks += 1
    if not cond:
        failures.append(msg)


def run_legacy(command, cwd, tool="Bash"):
    payload = json.dumps({
        "tool_name": tool,
        "tool_input": {"command": command},
        "cwd": str(cwd),
    })
    return subprocess.run([sys.executable, str(HOOK)], input=payload,
                          capture_output=True, text=True)


def run_agy(command, cwd, use_workspace_paths=False):
    payload = {
        "hookEventName": "PreToolUse",
        "toolCall": {"name": "run_command", "args": {"CommandLine": command}},
    }
    if use_workspace_paths:
        payload["workspacePaths"] = [str(cwd)]
    else:
        payload["cwd"] = str(cwd)
    return subprocess.run([sys.executable, str(HOOK)], input=json.dumps(payload),
                          capture_output=True, text=True)


def main():
    with tempfile.TemporaryDirectory() as td:
        repo = Path(td)
        git = ["git", "-C", td, "-c", "user.name=t", "-c", "user.email=t@t"]
        subprocess.run(git[:3] + ["init", "-q", "-b", "main"], check=True)
        subprocess.run(git + ["commit", "-q", "--allow-empty", "-m", "i"],
                       check=True)

        # Claude / OpenCode contract (exit 2 on block)
        for test, commands in BLOCKED.items():
            for c in commands:
                r = run_legacy(c, repo)
                check(r.returncode == 2, f"legacy {test} not blocked: {c!r}")
        for c in PASSED:
            r = run_legacy(c, repo)
            check(r.returncode == 0, f"legacy harmless blocked: {c!r}")
        check(run_legacy("git merge topic", repo, tool="shell").returncode == 2,
              "opencode shell tool name blocked")

        # AGY strict protojson contract (ALWAYS exit 0)
        for test, commands in BLOCKED.items():
            for c in commands:
                r = run_agy(c, repo)
                data = json.loads(r.stdout) if r.stdout.strip() else {}
                check(r.returncode == 0 and data.get("decision") == "deny"
                      and isinstance(data.get("reason"), str)
                      and set(data.keys()) == {"decision", "reason"},
                      f"agy {test} bad block for {c!r}: rc={r.returncode} out={r.stdout!r}")
        for c in PASSED:
            r = run_agy(c, repo)
            data = json.loads(r.stdout) if r.stdout.strip() else None
            check(r.returncode == 0 and data == {},
                  f"agy harmless bad allow for {c!r}: rc={r.returncode} out={r.stdout!r}")
        r = run_agy("git push origin main", repo, use_workspace_paths=True)
        check(r.returncode == 0 and json.loads(r.stdout)["decision"] == "deny",
              "agy falls back to workspacePaths")

        # Global options (-C <dir>, chained relative -C, --git-dir, -c, -F)
        parent = Path(td).parent
        sub = repo / "sub"
        sub.mkdir()
        (repo / "msg_bad.txt").write_text("x\n\nCo-Authored-By: a <b@c>\n", encoding="utf-8")
        (repo / "msg_ok.txt").write_text("normal commit\n", encoding="utf-8")
        global_blocked = [
            (f"git -C {repo} push origin main", parent),
            (f"git -C {repo} push", parent),
            (f"git -C {repo} merge feature", parent),
            (f'git -C {repo} commit -m "x\n\nCo-Authored-By: a <b@c>"', parent),
            (f"git -C {repo.name} push origin main", parent),
            (f"git -C {repo.name} -C sub -C .. push origin main", parent),
            (f"git -C {repo} commit -F msg_bad.txt", parent),
            (f"git -C {repo} commit --file=msg_bad.txt", parent),
            (f"git --git-dir {repo}/.git push origin main", parent),
            (f"git --git-dir={repo}/.git push", parent),
            (f"git --git-dir={repo}/.git --work-tree={repo} merge feature", parent),
            (f"git -C {repo.name} --git-dir .git push origin main", parent),
            ("git -c commit.gpgsign=false push origin main", repo),
        ]
        global_passed = [
            (f'git -C {repo} commit -m "normal commit"', parent),
            (f"git -C {repo} commit -F msg_ok.txt", parent),
            (f"git -C {repo} push origin feature", parent),
            (f"git -C {repo}", parent),
        ]
        for c, cwd in global_blocked:
            r = run_legacy(c, cwd)
            check(r.returncode == 2, f"legacy global-opt not blocked: {c!r}")
            ra = run_agy(c, cwd)
            da = json.loads(ra.stdout) if ra.stdout.strip() else {}
            check(ra.returncode == 0 and da.get("decision") == "deny",
                  f"agy global-opt not blocked: {c!r}: rc={ra.returncode} out={ra.stdout!r}")
        for c, cwd in global_passed:
            r = run_legacy(c, cwd)
            check(r.returncode == 0, f"legacy global-opt harmless blocked: {c!r}")
            ra = run_agy(c, cwd)
            da = json.loads(ra.stdout) if ra.stdout.strip() else None
            check(ra.returncode == 0 and da == {},
                  f"agy global-opt harmless blocked: {c!r}: rc={ra.returncode} out={ra.stdout!r}")

    if failures:
        print(f"FAIL ({len(failures)})")
        for f in failures:
            print("  " + f)
        return 1
    print(f"ok: git guard (dual-protocol), {checks} checks passed")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
