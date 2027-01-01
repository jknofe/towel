#!/usr/bin/env python3
"""SessionStart hook: inject `.towel/notes.md` into session context.

Runs `python3 .towel/tools/notes_check.py --session`, which owns the size cap,
header, and freshness flags.

Dual-protocol:
- Antigravity (AGY): detects `hookEventName` or `conversationId`, wraps output
  in `{"injectSteps": [{"systemMessage": {"systemMessage": ...}}]}` (or `{}`
  when empty) and exits 0.
- Claude Code: prints plain stdout (injected directly into context). Skips
  when `agent_type` is `worker`.

Fails open: any error, missing tool, or timeout exits 0 without blocking
session startup.
"""
import json
import os
import subprocess
import sys
from pathlib import Path

is_agy = False
try:
    try:
        data = json.load(sys.stdin)
    except Exception:
        data = {}
    if not isinstance(data, dict):
        data = {}
    is_agy = "hookEventName" in data or "conversationId" in data
    if not is_agy and data.get("agent_type") == "worker":
        sys.exit(0)

    root = None
    cwd = data.get("cwd")
    if isinstance(cwd, str) and os.path.isdir(cwd):
        root = Path(cwd)
    if root is None:
        ws = data.get("workspacePaths")
        if isinstance(ws, list) and ws and isinstance(ws[0], str) and os.path.isdir(ws[0]):
            root = Path(ws[0])
    if root is None:
        root = Path(__file__).resolve().parents[2]

    tool = root / ".towel" / "tools" / "notes_check.py"
    if not tool.is_file():
        if is_agy:
            print("{}")
        sys.exit(0)

    r = subprocess.run([sys.executable, str(tool), "--session"],
                       capture_output=True, text=True, timeout=10,
                       cwd=str(root))
    text = r.stdout.strip() if r.returncode == 0 else ""
    if is_agy:
        if text:
            print(json.dumps({
                "injectSteps": [
                    {"systemMessage": {"systemMessage": text}}
                ]
            }))
        else:
            print("{}")
    elif text:
        sys.stdout.write(r.stdout)
except SystemExit:
    raise
except BaseException:
    if is_agy:
        print("{}")
sys.exit(0)
