#!/usr/bin/env python3
"""Pre-tool hook: enforce the two git guardrails deterministically.

AGENTS.md states them as protocol; instructions are advisory, hooks are not.
Blocked, with the reason fed back to the agent:

- merging into the default branch: `git merge` while on it, `git push` that
  targets it, `gh pr merge`
- a commit whose message carries a co-author line (`Co-Authored-By:`, or a
  `--trailer` adding one)

Dual-protocol for all three towel harnesses:
- Antigravity (AGY): camelCase protojson (`toolCall.args.CommandLine`, `cwd`,
  `workspacePaths`). Deny prints `{"decision": "deny", "reason": ...}` and
  exits 0 (non-zero exits fail open in AGY workspace hooks). Allow prints `{}`
  and exits 0.
- Claude Code / OpenCode: snake_case payload (`tool_input.command`, `cwd`).
  Deny prints `permissionDecision` / `hookSpecificOutput` JSON, prints the
  reason to stderr, and exits 2.
"""
import json
import os
import re
import shlex
import subprocess
import sys

CO_AUTHOR = re.compile(r"co-authored-by", re.IGNORECASE)
GIT_GLOBAL_VALUE_OPTS = {
    "-C", "-c", "--git-dir", "--work-tree", "--namespace", "--config-env",
}
IS_AGY = False


def run(*args, repo_dir=None, git_dir=None):
    cmd = ["git"]
    if repo_dir:
        cmd += ["-C", repo_dir]
    if git_dir:
        cmd += ["--git-dir", git_dir]
    cmd += list(args)
    r = subprocess.run(cmd, capture_output=True, text=True)
    return r.stdout.strip() if r.returncode == 0 else ""


def default_branches(repo_dir=None, git_dir=None):
    """The default branch under every name it answers to."""
    names = set()
    ref = run("symbolic-ref", "--short", "refs/remotes/origin/HEAD",
              repo_dir=repo_dir, git_dir=git_dir)
    if ref:
        names.add(ref.split("/", 1)[-1])
        names.add(ref)
    for cand in ("main", "master"):
        if run("rev-parse", "--verify", "--quiet", f"refs/heads/{cand}",
               repo_dir=repo_dir, git_dir=git_dir):
            names.add(cand)
    return names


def current_branch(repo_dir=None, git_dir=None):
    return run("rev-parse", "--abbrev-ref", "HEAD",
               repo_dir=repo_dir, git_dir=git_dir)


def parse_git_cmd(tokens):
    """Consume global git options; return (sub, args, rest, target_dir, git_dir)."""
    i = 0
    target_dir = None
    git_dir = None
    while i < len(tokens):
        tok = tokens[i]
        if tok == "--":
            i += 1
            break
        if tok in GIT_GLOBAL_VALUE_OPTS:
            if i + 1 < len(tokens):
                val = tokens[i + 1]
                if tok == "-C":
                    target_dir = val if (target_dir is None or os.path.isabs(val)) else os.path.join(target_dir, val)
                elif tok == "--git-dir":
                    git_dir = val
            i += 2
            continue
        if tok.startswith("--git-dir="):
            git_dir = tok[len("--git-dir="):]
            i += 1
            continue
        if tok.startswith("-"):
            i += 1
            continue
        break
    if i >= len(tokens):
        return None, [], [], target_dir, git_dir
    sub = tokens[i]
    rest = tokens[i + 1:]
    sub_args = [a for a in rest if not a.startswith("-")]
    return sub, sub_args, rest, target_dir, git_dir


def segments(command):
    """Split a shell line into simple commands on && || ; |."""
    try:
        words = shlex.split(command)
    except ValueError:
        return []
    out, cur = [], []
    for w in words:
        if w in ("&&", "||", ";", "|"):
            if cur:
                out.append(cur)
            cur = []
        else:
            cur.append(w)
    if cur:
        out.append(cur)
    return [s for seg in out for s in unwrap(seg)]


def unwrap(seg):
    """Strip an `rtk` command proxy so the wrapped call is judged."""
    if not seg or seg[0] != "rtk":
        return [seg]
    rest = [w for w in seg[1:] if w not in ("--ultra-compact", "--skip-env")]
    if rest[:1] == ["proxy"]:
        return [rest[1:]]
    if rest[:1] == ["run"]:
        rest = [w for w in rest[1:] if w not in ("-c", "--command")]
        return segments(" ".join(rest))
    return [rest]


def allow():
    if IS_AGY:
        print("{}")
    sys.exit(0)


def block(reason):
    if IS_AGY:
        print(json.dumps({"decision": "deny", "reason": reason}))
        sys.exit(0)
    print(json.dumps({
        "permissionDecision": "deny",
        "permissionDecisionReason": reason,
        "hookSpecificOutput": {
            "hookEventName": "PreToolUse",
            "permissionDecision": "deny",
            "permissionDecisionReason": reason,
        },
    }))
    print(reason, file=sys.stderr)
    sys.exit(2)


try:
    data = json.load(sys.stdin)
except Exception:
    sys.exit(0)

if not isinstance(data, dict):
    sys.exit(0)

IS_AGY = "hookEventName" in data or "toolCall" in data

if IS_AGY:
    tool_call = data.get("toolCall") or {}
    args_dict = tool_call.get("args") if isinstance(tool_call, dict) else None
    command = args_dict.get("CommandLine") if isinstance(args_dict, dict) else None
else:
    tool_input = data.get("tool_input") or data.get("toolArgs") or {}
    command = tool_input.get("command") if isinstance(tool_input, dict) else None

if not isinstance(command, str):
    allow()
if "git" not in command and "gh" not in command:
    allow()

cwd = data.get("cwd")
if not (cwd and os.path.isdir(cwd)) and IS_AGY:
    ws = data.get("workspacePaths")
    if isinstance(ws, list) and ws and isinstance(ws[0], str) and os.path.isdir(ws[0]):
        cwd = ws[0]
if cwd and os.path.isdir(cwd):
    os.chdir(cwd)

defaults = default_branches()
head = current_branch()
switching_to_default = False

for seg in segments(command):
    if not seg:
        continue
    try:
        gi = seg.index("git")
    except ValueError:
        gi = -1
    if seg[0] == "gh" and seg[1:3] == ["pr", "merge"]:
        block("Blocked: `gh pr merge` merges into the default branch. "
              "The user merges; stop at the pull request.")
    if gi == -1:
        continue
    sub, sub_args, rest, target_dir, git_dir = parse_git_cmd(seg[gi + 1:])
    if not sub:
        continue
    eff_dir = target_dir if (target_dir and os.path.isdir(target_dir)) else None
    eff_git_dir = None
    if git_dir:
        cand = git_dir if (os.path.isabs(git_dir) or not eff_dir) else os.path.join(eff_dir, git_dir)
        if os.path.isdir(cand):
            eff_git_dir = os.path.abspath(cand)
    if eff_dir or eff_git_dir:
        seg_defaults = default_branches(repo_dir=eff_dir, git_dir=eff_git_dir)
        seg_head = current_branch(repo_dir=eff_dir, git_dir=eff_git_dir)
    else:
        seg_defaults = defaults
        seg_head = head

    if sub in ("checkout", "switch") and any(a in seg_defaults for a in sub_args):
        switching_to_default = True

    if sub == "merge" and (seg_head in seg_defaults or switching_to_default):
        block(f"Blocked: merging into the default branch ({seg_head or 'default'}). "
              "Never merge into it unasked; leave the branch or pull request "
              "for the user to merge.")

    if sub == "push":
        targets = sub_args
        refspecs = targets[1:] if targets else []
        if not refspecs and seg_head in seg_defaults:
            block(f"Blocked: pushing the default branch ({seg_head}) directly. "
                  "Push a feature branch and open a pull request instead.")
        for spec in refspecs:
            dest = spec.split(":", 1)[-1].lstrip("+")
            if dest.startswith("refs/heads/"):
                dest = dest[len("refs/heads/"):]
            if dest in seg_defaults:
                block(f"Blocked: pushing to the default branch ({dest}). "
                      "Push a feature branch and open a pull request instead.")

    if sub == "commit":
        tail = " ".join(rest)
        for i, a in enumerate(rest):
            path = None
            if a in ("-F", "--file") and i + 1 < len(rest):
                path = rest[i + 1]
            elif a.startswith("--file="):
                path = a[len("--file="):]
            if path and target_dir and not os.path.isabs(path):
                candidate = os.path.join(target_dir, path)
                if os.path.isfile(candidate):
                    path = candidate
            if path and os.path.isfile(path):
                try:
                    tail += "\n" + open(path, encoding="utf-8",
                                         errors="replace").read()
                except OSError:
                    pass
        if CO_AUTHOR.search(tail):
            block("Blocked: the commit message carries a co-author line. "
                  "Never add Co-Authored-By or any co-author trailer; commit "
                  "again without it.")

allow()
