#!/usr/bin/env python3
"""PreToolUse hook (AGY): pin `invoke_subagent` `Model` from `.towel/towel.json`.

AGY custom agent files (`.agents/agents/*.md`) accept only coarse tier names
(`inherit`, `flash`, `pro`) and override `invoke_subagent`'s `Model` argument.
In AGY 1.6.7, `model: pro` resolves to `gemini-helium-tiered-xhigh` rather than
`gemini-4-neon-high`. By omitting `model:` from `.agents/agents/*.md` and
rewriting `Model` here via protojson `overwrite`, `worker` and `reviewer`
always run on the exact model configured in `.towel/towel.json`.

Fails open (`{}` + exit 0) on any error or when a role is set to `inherit`.
"""
import json
import os
import sys
from pathlib import Path


def resolve_root(data):
    cwd = data.get("cwd")
    if isinstance(cwd, str) and os.path.isdir(cwd):
        return Path(cwd)
    ws = data.get("workspacePaths")
    if isinstance(ws, list) and ws and isinstance(ws[0], str) and os.path.isdir(ws[0]):
        return Path(ws[0])
    return Path(__file__).resolve().parents[2]


def main():
    try:
        data = json.load(sys.stdin)
    except Exception:
        print("{}")
        return 0
    if not isinstance(data, dict):
        print("{}")
        return 0

    tool_call = data.get("toolCall")
    if not isinstance(tool_call, dict) or tool_call.get("name") != "invoke_subagent":
        print("{}")
        return 0
    args = tool_call.get("args")
    if not isinstance(args, dict):
        print("{}")
        return 0
    role = args.get("TypeName")
    if not isinstance(role, str) or not role:
        print("{}")
        return 0

    root = resolve_root(data)
    stamp = root / ".towel" / "towel.json"
    if not stamp.is_file():
        print("{}")
        return 0
    try:
        models = json.loads(stamp.read_text(encoding="utf-8")).get("models")
    except (OSError, ValueError, AttributeError):
        print("{}")
        return 0
    if not isinstance(models, dict):
        print("{}")
        return 0

    target = models.get(role)
    if isinstance(target, str) and target.strip() and target.strip().lower() != "inherit":
        print(json.dumps({
            "decision": "allow",
            "overwrite": {"Model": target.strip()},
        }))
        return 0

    print("{}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
