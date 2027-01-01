#!/usr/bin/env python3
"""Audit delegation, review ownership, and commits from exported OpenCode sessions."""
import argparse
import json
import re
from collections import Counter, defaultdict
from pathlib import Path


def get_tool_calls(msgs):
    calls = []
    for m in msgs:
        if m.get("type") != "assistant":
            continue
        for p in m.get("content") or []:
            if isinstance(p, dict) and (
                p.get("type") in ("tool", "tool-invocation", "tool_call")
                or "tool" in str(p.get("type") or "")
            ):
                calls.append(p)
    return calls


def tool_input(part):
    st = part.get("state") or {}
    return part.get("input") or st.get("input") or part.get("args") or {}


def tool_name(part):
    return str(part.get("name") or part.get("tool") or "").lower()


def is_notes_path(path_text: str) -> bool:
    return ".towel" in path_text or ".ai" in path_text or "AGENTS.md" in path_text


def main() -> None:
    ap = argparse.ArgumentParser(
        description="Audit main/worker/reviewer delegation in an exported OpenCode session tree."
    )
    ap.add_argument("--export-dir", required=True, help="Directory of exported ses_*.json files.")
    ap.add_argument("--root-session", required=True, help="Root session ID (ses_...).")
    ap.add_argument(
        "--results-json",
        default=None,
        help="Optional results.json from parse_bench10.py to include half-by-half role USD.",
    )
    ap.add_argument("--out", default=None, help="Optional output file path.")
    args = ap.parse_args()

    exp_dir = Path(args.export_dir)
    root_sid = args.root_session

    sessions = {}
    for p in sorted(exp_dir.glob("*.json")):
        d = json.loads(p.read_text(encoding="utf-8"))
        sessions[d["info"]["id"]] = d

    if root_sid not in sessions:
        raise SystemExit(f"Root session {root_sid} not found in {exp_dir}")

    root = sessions[root_sid]
    parent_map = {}
    for sid, d in sessions.items():
        pid = d["info"].get("parentID")
        if pid:
            parent_map[sid] = pid
        for m in d.get("messages") or []:
            if m.get("type") != "assistant":
                continue
            for part in m.get("content") or []:
                if isinstance(part, dict) and "tool" in str(part.get("type") or ""):
                    blob = json.dumps(part)
                    for match in re.findall(r"ses_[A-Za-z0-9]+", blob):
                        if match != sid and match in sessions:
                            parent_map.setdefault(match, sid)

    lines = [
        f"=== AUDIT: {root_sid} ===",
        f"Total sessions exported: {len(sessions)}",
    ]

    user_idx = 0
    cur_step = None
    step_turns = Counter()
    step_tools = defaultdict(Counter)
    step_shell_cmds = defaultdict(list)
    step_reads = defaultdict(list)
    step_edits = defaultdict(list)
    step_tasks = defaultdict(list)
    main_total_tools = Counter()

    for m in root.get("messages") or []:
        mt = m.get("type")
        if mt == "user":
            user_idx += 1
            cur_step = user_idx
            continue
        if mt == "assistant" and cur_step is not None:
            step_turns[cur_step] += 1
            for p in get_tool_calls([m]):
                tn = tool_name(p)
                inp = tool_input(p)
                step_tools[cur_step][tn] += 1
                main_total_tools[tn] += 1
                if tn in ("bash", "shell"):
                    cmd = str(inp.get("command") or inp.get("cmd") or "")
                    step_shell_cmds[cur_step].append(cmd)
                elif tn in ("read", "grep", "glob"):
                    target = str(
                        inp.get("filePath") or inp.get("path") or inp.get("pattern") or ""
                    )
                    step_reads[cur_step].append(f"{tn}:{target}")
                elif tn in ("edit", "write"):
                    target = str(inp.get("filePath") or inp.get("path") or "")
                    step_edits[cur_step].append(f"{tn}:{target}")
                elif tn in ("task", "subagent"):
                    agent = str(inp.get("subagent_type") or inp.get("agent") or "")
                    prompt = str(inp.get("prompt") or "")
                    step_tasks[cur_step].append((agent, prompt))

    lines.append("\n## Main tool totals")
    for k, v in main_total_tools.most_common():
        lines.append(f"  {k}: {v}")

    lines.append("\n## Per-step Main activity")
    waiver_count = 0
    main_code_reads = 0
    main_code_edits = 0
    main_checks = 0
    main_host_commits = 0
    main_notes_commits = 0
    main_diffs = 0
    main_direct_reviewers = 0

    for s in sorted(step_turns):
        lines.append(f"\nStep {s}: {step_turns[s]} main turns, tools={dict(step_tools[s])}")
        for r in step_reads[s]:
            is_notes = is_notes_path(r)
            if not is_notes:
                main_code_reads += 1
            lines.append(f"  READ: {r}" + (" [notes]" if is_notes else " [CODE]"))
        for e in step_edits[s]:
            is_notes = is_notes_path(e)
            if not is_notes:
                main_code_edits += 1
            lines.append(f"  EDIT: {e}" + (" [notes]" if is_notes else " [CODE]"))
        for c in step_shell_cmds[s]:
            cs = " ".join(c.split())
            flags = []
            if re.search(r"docker\s+run|pytest|ruff|\bnpm\s+(test|run)|vitest", cs):
                flags.append("CHECK")
                main_checks += 1
            if "git commit" in cs or "git -C .towel commit" in cs or "git -C .ai commit" in cs:
                if ".towel" in cs or ".ai" in cs:
                    flags.append("NOTES_COMMIT")
                    main_notes_commits += 1
                else:
                    flags.append("HOST_COMMIT")
                    main_host_commits += 1
            if "git diff" in cs or "git show" in cs:
                flags.append("DIFF")
                main_diffs += 1
            lines.append(f"  SHELL [{'/'.join(flags) or 'other'}]: {cs[:180]}")
        for agent, prompt in step_tasks[s]:
            pl = prompt.lower()
            waived = bool(
                re.search(
                    r"waiv|no review|skip review|without review|"
                    r"do not (run|invoke|spawn).*review",
                    pl,
                )
            )
            asks_commit = bool(re.search(r"\bcommit\b", pl))
            if agent.lower() == "worker" and waived:
                waiver_count += 1
            if agent.lower() == "reviewer":
                main_direct_reviewers += 1
            lines.append(
                f"  SUBAGENT -> {agent} "
                f"(waived={waived}, asks_commit={asks_commit}, prompt_chars={len(prompt)})"
            )

    lines.append("\n## Child sessions (workers & reviewers)")
    workers = []
    reviewers = []
    ordered = sorted(
        sessions.items(),
        key=lambda kv: (kv[1]["info"].get("time") or {}).get("created") or 0,
    )
    for sid, d in ordered:
        if sid == root_sid:
            continue
        info = d["info"]
        agent = str(info.get("agent") or "").lower()
        pid = parent_map.get(sid) or info.get("parentID")
        p_agent = (
            "main"
            if pid == root_sid
            else str((sessions.get(pid) or {}).get("info", {}).get("agent") or pid)
        )
        msgs = d.get("messages") or []
        calls = get_tool_calls(msgs)
        shell_commits = 0
        sub_spawns = []
        for c in calls:
            tn = tool_name(c)
            inp = tool_input(c)
            if tn in ("bash", "shell"):
                cmd = str(inp.get("command") or inp.get("cmd") or "")
                if "git commit" in cmd:
                    shell_commits += 1
            elif tn in ("task", "subagent"):
                reused = bool(
                    inp.get("sessionID") or inp.get("session_id") or inp.get("resume")
                )
                sub_spawns.append((str(inp.get("subagent_type") or inp.get("agent") or ""), reused))

        last_text = ""
        for m in msgs:
            if m.get("type") == "assistant":
                for part in m.get("content") or []:
                    if isinstance(part, dict) and part.get("type") == "text":
                        last_text = part.get("text") or last_text

        verdict = None
        if agent == "reviewer":
            if re.search(r"VERDICT:\s*PASS", last_text, re.I):
                verdict = "PASS"
            elif re.search(r"VERDICT:\s*(FIX|FAIL|REVISE|CHANGES)", last_text, re.I):
                verdict = "FIX"
            else:
                verdict = "OTHER"
            reviewers.append((sid, p_agent, verdict))
        elif agent == "worker":
            workers.append((sid, p_agent, shell_commits, sub_spawns))

        lines.append(
            f"  {agent:8s} {sid} parent={p_agent:8s} title={info.get('title')!r} "
            f"tools={len(calls)} spawns={sub_spawns} commits={shell_commits} verdict={verdict}"
        )

    spawned_rev = sum(1 for w in workers if any(x[0].lower() == "reviewer" for x in w[3]))
    committed = sum(1 for w in workers if w[2] > 0)
    rev_worker = sum(1 for r in reviewers if r[1] == "worker")
    rev_main = sum(1 for r in reviewers if r[1] == "main")

    lines.extend(
        [
            "\n## Summary counters",
            f"  main_code_reads (non-notes): {main_code_reads}",
            f"  main_code_edits (non-notes): {main_code_edits}",
            f"  main_checks (docker/pytest/ruff/npm): {main_checks}",
            f"  main_host_commits: {main_host_commits}",
            f"  main_notes_commits: {main_notes_commits}",
            f"  main_diffs: {main_diffs}",
            f"  main_direct_reviewers: {main_direct_reviewers}",
            f"  worker_review_waivers: {waiver_count}",
            f"  workers: {len(workers)} (spawned reviewer: {spawned_rev}, committed: {committed})",
            f"  reviewers: {len(reviewers)} (parent=worker: {rev_worker}, parent=main: {rev_main})",
        ]
    )

    if args.results_json:
        res = json.loads(Path(args.results_json).read_text(encoding="utf-8"))
        lines.append("\n## Half-by-half role split (Opus 5.5 / Sonnet 5.5 USD)")
        for arm_key in ("arm_a", "arm_b"):
            if arm_key not in res:
                continue
            arm = res[arm_key]
            lines.append(f"  {arm['arm']}:")
            for hkey in ("h1", "h2"):
                hr = arm["by_half_role"][hkey]
                parts = [
                    f"{r}=${hr[r]['api_usd']:.2f} ({hr[r]['turns']}t)"
                    for r in ("main", "worker", "reviewer", "compaction")
                    if r in hr
                ]
                lines.append(f"    {hkey}: " + ", ".join(parts))

    out = "\n".join(lines) + "\n"
    if args.out:
        Path(args.out).write_text(out, encoding="utf-8")
    print(out)


if __name__ == "__main__":
    main()
