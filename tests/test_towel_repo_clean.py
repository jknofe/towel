#!/usr/bin/env python3
"""Dual-protocol tests for templates/hooks/towel_repo_clean.py (AGY + Claude/OpenCode).

Run: python3 tests/test_towel_repo_clean.py
"""
import json
import subprocess
import sys
import tempfile
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent
HOOK = REPO / "templates/hooks/towel_repo_clean.py"

FAILS = []
N = [0]


def check(cond, msg):
    N[0] += 1
    if not cond:
        FAILS.append(msg)


def run_hook(payload):
    r = subprocess.run([sys.executable, str(HOOK)],
                       input=json.dumps(payload), capture_output=True,
                       text=True)
    return r.returncode, json.loads(r.stdout)


def make_repo(with_git=True):
    root = Path(tempfile.mkdtemp())
    (root / ".towel").mkdir()
    (root / ".towel/notes.md").write_text("# Notes\n- hi\n", encoding="utf-8")
    if with_git:
        subprocess.run(["git", "-C", str(root / ".towel"), "init", "-q"],
                       check=True)
    return root


def main():
    # Clean .towel -> allow stop on both protocols.
    root = make_repo()
    subprocess.run(["git", "-C", str(root / ".towel"), "add", "notes.md"],
                   check=True)
    subprocess.run(["git", "-C", str(root / ".towel"),
                    "-c", "user.name=t", "-c", "user.email=t@t",
                    "commit", "-q", "-m", "init"], check=True)
    rc, out = run_hook({"cwd": str(root)})
    check(rc == 0 and out == {}, f"legacy clean: {out}")
    rc, out = run_hook({"hookEventName": "Stop", "cwd": str(root),
                        "continuationActive": False,
                        "terminationReason": "NO_TOOL_CALL"})
    check(rc == 0 and out == {}, f"agy clean: {out}")

    # Dirty .towel -> block on legacy, continue on AGY (both exit 0).
    (root / ".towel/notes.md").write_text("# Notes\n- changed\n",
                                          encoding="utf-8")
    rc, out = run_hook({"cwd": str(root)})
    check(rc == 0 and out.get("decision") == "block"
          and "notes.md" in out.get("reason", "")
          and "never use `git -C .towel add -A`" in out.get("reason", "").lower().replace("git -c", "git -C").replace("add -a", "add -A"),
          f"legacy dirty: {out}")
    rc, out = run_hook({"cwd": str(root), "stop_hook_active": True})
    check(rc == 0 and out == {}, f"legacy second pass lets stop: {out}")

    rc, out = run_hook({"hookEventName": "Stop", "cwd": str(root),
                        "continuationActive": False,
                        "terminationReason": "NO_TOOL_CALL"})
    check(rc == 0 and out.get("decision") == "continue"
          and set(out.keys()) == {"decision", "reason"}
          and "notes.md" in out["reason"],
          f"agy dirty: {out}")
    rc, out = run_hook({"hookEventName": "Stop", "cwd": str(root),
                        "continuationActive": True,
                        "terminationReason": "NO_TOOL_CALL"})
    check(rc == 0 and out == {}, f"agy continuationActive lets stop: {out}")
    for reason_code in ("USER_CANCELED", "ERROR", "MAX_INVOCATIONS"):
        rc, out = run_hook({"hookEventName": "Stop", "cwd": str(root),
                            "continuationActive": False,
                            "terminationReason": reason_code})
        check(rc == 0 and out == {}, f"agy skips {reason_code}: {out}")

    # Healing missing .towel/.git.
    bare = make_repo(with_git=False)
    rc, out = run_hook({"hookEventName": "Stop",
                        "workspacePaths": [str(bare)],
                        "continuationActive": False,
                        "terminationReason": "NO_TOOL_CALL"})
    check((bare / ".towel/.git").exists(), "healed missing .towel/.git")
    check(rc == 0 and out.get("decision") == "continue"
          and "Created the missing .towel git repository" in out["reason"],
          f"healed prompt: {out}")

    # No .towel dir -> silent.
    empty = Path(tempfile.mkdtemp())
    rc, out = run_hook({"cwd": str(empty)})
    check(rc == 0 and out == {}, f"no .towel dir: {out}")

    if FAILS:
        for m in FAILS:
            print(f"FAIL {m}")
        return 1
    print(f"ok: towel repo clean (dual-protocol), {N[0]} checks passed")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
