#!/usr/bin/env python3
"""Pre-tool hook of the `reviewer` and `worker` subagents.

Enforces two role boundaries deterministically:
- `reviewer`: read-only shell allowlist (`git diff|show|log|status`,
  `grep`, `rg`, `cat`, `ls`, `head`, `tail`, `wc`, `gh pr view|diff|checks`,
  `gh run view`), rejecting redirects, substitutions, `--output`, and `--pre`.
- `worker`: may spawn only `reviewer` (with no model override), never any
  other subagent.

Dual-protocol:
- Antigravity (AGY): detects `hookEventName` or `toolCall`. Handles
  `toolCall.name == "invoke_subagent"` (checks `args.TypeName` and `args.Model`)
  and `toolCall.name == "run_command"` (checks `args.CommandLine`). Deny prints
  `{"decision": "deny", "reason": ...}` and exits 0 (non-zero exits fail open
  in AGY workspace hooks). Allow prints `{}` and exits 0.
- Claude Code: handles `tool_name == "Agent"` and `Bash` (`tool_input.command`).
  Deny prints JSON + stderr and exits 2.
"""
import json
import os
from pathlib import Path
import shlex
import sys

# Synced with const.REVIEWER_SHELL (tests/test_reviewer_guard.py checks equality).
ALLOWED = ["git diff", "git show", "git log", "git status", "grep", "rg",
           "cat", "ls", "head", "tail", "wc", "gh pr view", "gh pr diff",
           "gh pr checks", "gh run view"]

SEPARATORS = ("&&", "||", ";", "|")
WRITERS = ("--output", "--pre")
PUNCT = set("();<>|&")
IS_AGY = False


def tokens(command):
    lex = shlex.shlex(command, posix=True, punctuation_chars=True)
    lex.whitespace_split = True
    return list(lex)


def segments(toks):
    out, cur = [], []
    for t in toks:
        if t in SEPARATORS:
            out.append(cur)
            cur = []
        else:
            cur.append(t)
    out.append(cur)
    return out


def unwrap(seg):
    """Unwrap `rtk` proxy invocations so the real command is checked."""
    if not seg or seg[0] != "rtk":
        return [seg]
    rest = [w for w in seg[1:] if w not in ("--ultra-compact", "--skip-env")]
    if rest[:1] == ["proxy"]:
        return [rest[1:]]
    if rest[:1] == ["run"]:
        rest = [w for w in rest[1:] if w not in ("-c", "--command")]
        return [s for part in segments(tokens(" ".join(rest)))
                for s in unwrap(part)]
    if rest[:1] == ["read"]:
        return [["cat"] + rest[1:]]
    return [rest]


def allowed(seg):
    if not seg:
        return True
    words = list(seg)
    if words[0] == "git" and words[1:2] == ["-C"] and len(words) > 3:
        words = ["git"] + words[3:]
    for entry in ALLOWED:
        head = entry.split()
        if words[:len(head)] == head:
            return not any(w == f or w.startswith(f + "=")
                           for w in words for f in WRITERS)
    return False


def clean(toks):
    """Strip harmless stderr redirects (`2>&1`, `2>/dev/null`); reject others."""
    out, i = [], 0
    while i < len(toks):
        t = toks[i]
        nxt = toks[i + 1] if i + 1 < len(toks) else ""
        if t in SEPARATORS:
            out.append(t)
        elif t == ">&" and nxt.isdigit() or t == ">" and nxt == "/dev/null":
            i += 1
        elif t and set(t) <= PUNCT:
            return None, f"`{t}`"
        else:
            out.append(t)
        i += 1
    return out, None


def check(command):
    """Return first reason command is not read-only, or None."""
    if "`" in command or "$(" in command or "<(" in command:
        return "a command or process substitution"
    toks, reason = clean(tokens(command.replace("\n", " ; ")))
    if reason:
        return reason
    for seg in segments(toks):
        for part in unwrap(seg):
            if not allowed(part):
                return "`" + " ".join(part[:3]) + "`"
    return None


def allow():
    if IS_AGY:
        print("{}")
    sys.exit(0)


def deny(msg):
    if IS_AGY:
        print(json.dumps({"decision": "deny", "reason": msg}))
        sys.exit(0)
    print(json.dumps({
        "permissionDecision": "deny",
        "permissionDecisionReason": msg,
        "hookSpecificOutput": {
            "hookEventName": "PreToolUse",
            "permissionDecision": "deny",
            "permissionDecisionReason": msg,
        },
    }))
    print(msg, file=sys.stderr)
    sys.exit(2)


def block(reason):
    deny(f"Blocked: {reason} is outside the reviewer's read-only shell "
         "(git diff|show|log|status, grep, rg, cat, ls, head, tail, wc, gh pr "
         "view|diff|checks, gh run view). A review reads and runs "
         "nothing: report what you could not check instead of running "
         "it.")


try:
    data = json.load(sys.stdin)
except Exception:
    sys.exit(0)
if not isinstance(data, dict):
    sys.exit(0)

IS_AGY = "hookEventName" in data or "toolCall" in data

def configured_reviewer_model(data):
    """Return configured AGY reviewer model from `.towel/towel.json`, or ''."""
    cwd = data.get("cwd")
    root = Path(cwd) if isinstance(cwd, str) and os.path.isdir(cwd) else None
    if root is None:
        ws = data.get("workspacePaths")
        if isinstance(ws, list) and ws and isinstance(ws[0], str) and os.path.isdir(ws[0]):
            root = Path(ws[0])
    if root is None:
        root = Path(__file__).resolve().parents[2]
    stamp = root / ".towel" / "towel.json"
    if not stamp.is_file():
        return ""
    try:
        models = json.loads(stamp.read_text(encoding="utf-8")).get("models")
        val = models.get("reviewer") if isinstance(models, dict) else ""
        return val.strip() if isinstance(val, str) else ""
    except (OSError, ValueError, AttributeError):
        return ""


if IS_AGY:
    tool_call = data.get("toolCall") or {}
    if not isinstance(tool_call, dict):
        allow()
    tname = tool_call.get("name")
    targs = tool_call.get("args")
    if not isinstance(targs, dict):
        allow()
    if tname == "invoke_subagent":
        sub = targs.get("TypeName")
        if sub != "reviewer":
            deny(f"Blocked: the worker may spawn only `reviewer` (got {sub!r}), "
                 "for the review gate; never hand steps to another agent.")
        requested = targs.get("Model")
        if requested:
            configured = configured_reviewer_model(data)
            if not configured or requested != configured:
                deny(f"Blocked: do not override `reviewer` model to {requested!r}; "
                     "omit `Model` so `.towel/towel.json` controls it.")
        allow()
    command = targs.get("CommandLine") if tname == "run_command" else None
else:
    tool_input = data.get("tool_input") or data.get("toolArgs") or {}
    if data.get("tool_name") == "Agent":
        if not isinstance(tool_input, dict):
            allow()
        sub = tool_input.get("subagent_type")
        if sub != "reviewer":
            deny(f"Blocked: the worker may spawn only `reviewer` (got {sub!r}), "
                 "for the review gate; never hand steps to another agent.")
        if tool_input.get("model"):
            deny("Blocked: pass no model when spawning `reviewer`; its agent "
                 "file names its model.")
        allow()
    command = tool_input.get("command") if isinstance(tool_input, dict) else None

if not isinstance(command, str):
    allow()
try:
    reason = check(command)
except ValueError:
    allow()
if reason:
    block(reason)
allow()
