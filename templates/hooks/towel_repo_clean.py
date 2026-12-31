#!/usr/bin/env python3
"""Turn-end hook: keep the agent working while `.towel` has uncommitted changes.

Enforces the AGENTS.md protocol rule "commit .towel after changing it"
deterministically. Dual-protocol for all three towel harnesses:

- Antigravity (AGY): camelCase protojson (`continuationActive`,
  `terminationReason`, `cwd`, `workspacePaths`). Continues only on
  `NO_TOOL_CALL` when not already continuing; emits
  `{"decision": "continue", "reason": ...}` and exits 0.
- Claude Code / OpenCode: checks `stop_hook_active` / `stopHookActive`;
  emits `{"decision": "block", "reason": ...}` and exits 0.

If `.towel/` exists without `.towel/.git`, initializes the repo and asks for
the first commit. A second pass always lets the turn end so a broken repo
cannot trap the loop.
"""
import json
import os
import subprocess
import sys
from pathlib import Path

try:
    data = json.load(sys.stdin)
except Exception:
    data = {}

if not isinstance(data, dict):
    data = {}

is_agy = "hookEventName" in data or "continuationActive" in data

cwd = data.get("cwd")
if not (cwd and os.path.isdir(cwd)) and is_agy:
    ws = data.get("workspacePaths")
    if isinstance(ws, list) and ws and isinstance(ws[0], str) and os.path.isdir(ws[0]):
        cwd = ws[0]
if cwd and os.path.isdir(cwd):
    os.chdir(cwd)

if is_agy:
    if data.get("continuationActive"):
        print("{}")
        sys.exit(0)
    reason_code = data.get("terminationReason")
    if reason_code and reason_code != "NO_TOOL_CALL":
        print("{}")
        sys.exit(0)
else:
    if data.get("stop_hook_active") or data.get("stopHookActive"):
        print("{}")
        sys.exit(0)

if not Path(".towel").is_dir():
    print("{}")
    sys.exit(0)

healed = False
if not Path(".towel/.git").exists():
    try:
        init = subprocess.run(["git", "init", "-q", ".towel"],
                              capture_output=True, text=True)
    except OSError:
        init = None
    if init is None or init.returncode != 0:
        print("{}")
        sys.exit(0)
    healed = True

r = subprocess.run(
    ["git", "-C", ".towel", "status", "--porcelain"],
    capture_output=True, text=True,
)
if r.returncode == 0 and r.stdout.strip():
    dirty = [ln[3:].strip() for ln in r.stdout.splitlines() if ln.strip()]
    shown = ", ".join(dirty[:8]) + (" ..." if len(dirty) > 8 else "")
    reason = (
        "Created the missing .towel git repository; commit its current "
        "content now: git -C .towel add " + " ".join(dirty) + " && git -C "
        '.towel commit -m "init: track .towel".'
    ) if healed else (
        "Uncommitted .towel changes: " + shown + ". Commit the ones you "
        "changed now: git -C .towel add <your paths> && git -C .towel "
        'commit -m "<short summary>". Never use `git -C .towel add -A`.'
    )
    decision = "continue" if is_agy else "block"
    print(json.dumps({"decision": decision, "reason": reason}))
    sys.exit(0)

print("{}")
sys.exit(0)
