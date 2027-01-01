#!/usr/bin/env python3
"""Recursive export and 10-step + compaction details parser for OpenCode benchmarks."""
import argparse
import json
import re
import subprocess
from collections import defaultdict
from pathlib import Path

PRICES = {
    "opus": {"input": 5.00, "cache_write": 6.25, "cache_read": 0.50, "output": 25.00},
    "sonnet": {"input": 3.00, "cache_write": 3.75, "cache_read": 0.30, "output": 15.00},
    "haiku": {"input": 1.00, "cache_write": 1.25, "cache_read": 0.10, "output": 5.00},
}
PRICES_OPUS_15_75 = {
    "opus": {"input": 15.00, "cache_write": 18.75, "cache_read": 1.50, "output": 75.00},
    "sonnet": PRICES["sonnet"],
    "haiku": PRICES["haiku"],
}


def model_family(model_obj):
    mid = str(model_obj.get("id", "") if isinstance(model_obj, dict) else (model_obj or "")).lower()
    for fam in ("opus", "sonnet", "haiku"):
        if fam in mid:
            return fam
    return "opus"


def calc_cost(tokens, family, table=PRICES):
    p = table.get(family, table["opus"])
    inp = tokens.get("input", 0) or 0
    out = tokens.get("output", 0) or 0
    reas = tokens.get("reasoning", 0) or 0
    cache = tokens.get("cache") or {}
    cread = cache.get("read", 0) or 0
    cwrite = cache.get("write", 0) or 0
    return (inp * p["input"] + cwrite * p["cache_write"] + cread * p["cache_read"] + (out + reas) * p["output"]) / 1_000_000.0


def empty_bucket():
    return {
        "input": 0, "cache_read": 0, "cache_write": 0, "output": 0, "reasoning": 0,
        "total_tokens": 0, "provider_cost_usd": 0.0, "api_usd": 0.0, "api_usd_opus_15_75": 0.0, "turns": 0,
    }


def add_to_bucket(b, tokens, provider_cost, family):
    inp = tokens.get("input", 0) or 0
    out = tokens.get("output", 0) or 0
    reas = tokens.get("reasoning", 0) or 0
    cache = tokens.get("cache") or {}
    cread = cache.get("read", 0) or 0
    cwrite = cache.get("write", 0) or 0
    b["input"] += inp
    b["cache_read"] += cread
    b["cache_write"] += cwrite
    b["output"] += out
    b["reasoning"] += reas
    b["total_tokens"] += inp + cread + cwrite + out + reas
    b["provider_cost_usd"] += provider_cost or 0.0
    b["api_usd"] += calc_cost(tokens, family, PRICES)
    b["api_usd_opus_15_75"] += calc_cost(tokens, family, PRICES_OPUS_15_75)
    b["turns"] += 1


def find_child_sessions(data, self_id):
    found = set()
    def walk(obj):
        if isinstance(obj, dict):
            for k, v in obj.items():
                if k in ("sessionID", "childID") and isinstance(v, str) and v.startswith("ses_") and v != self_id:
                    found.add(v)
                walk(v)
        elif isinstance(obj, list):
            for v in obj:
                walk(v)
    walk(data)
    return sorted(found)


def export_recursive(root_id: str, out_dir: Path):
    out_dir.mkdir(parents=True, exist_ok=True)
    visited, queue, parent_map = {}, [root_id], {}
    while queue:
        sid = queue.pop(0)
        if sid in visited:
            continue
        raw = subprocess.check_output(["opencode", "session", "export", sid], text=True)
        (out_dir / f"{sid}.json").write_text(raw)
        data = json.loads(raw)
        visited[sid] = data
        for c in find_child_sessions(data, sid):
            parent_map.setdefault(c, sid)
            if c not in visited and c not in queue:
                queue.append(c)
    return visited, parent_map


def count_tool_calls(messages):
    tools = subs = 0
    for m in messages:
        if m.get("type") != "assistant":
            continue
        for p in m.get("content") or []:
            if isinstance(p, dict) and (p.get("type") in ("tool", "tool-invocation", "tool_call") or "tool" in str(p.get("type") or "")):
                tools += 1
                name = str(p.get("name") or p.get("tool") or "").lower()
                if "subagent" in name or name == "task":
                    subs += 1
    return tools, subs


def extract_text(msg):
    return "\n".join(p["text"] for p in (msg.get("content") or []) if isinstance(p, dict) and p.get("type") == "text" and isinstance(p.get("text"), str))


def step_half_for_time(ts_ms, cutoff_ms):
    if not cutoff_ms or not ts_ms:
        return "h1"
    return "h1" if ts_ms <= cutoff_ms else "h2"


def parse_arm(arm_name: str, root_id: str, export_dir: Path, timings_path: Path):
    sessions, parent_map = export_recursive(root_id, export_dir)

    steps = []
    wall_total = 0.0
    step5_end_ms = None
    h1_wall = h2_wall = 0.0
    if timings_path.exists():
        for line in timings_path.read_text().splitlines():
            if not line.strip():
                continue
            rec = json.loads(line)
            steps.append(rec)
            s = float(rec.get("seconds", 0.0))
            wall_total += s
            if rec.get("step") == "5":
                step5_end_ms = (float(rec["end_wall"]) + float(rec.get("settle_sec", 0.0))) * 1000.0
            if step5_end_ms is None or rec.get("step") == "5":
                h1_wall += s
            else:
                h2_wall += s

    by_role = defaultdict(empty_bucket)
    by_model = defaultdict(empty_bucket)
    by_half = {"h1": empty_bucket(), "h2": empty_bucket()}
    by_half_role = {"h1": defaultdict(empty_bucket), "h2": defaultdict(empty_bucket)}
    total = empty_bucket()
    session_summaries = []
    compactions = []

    turn1_static_overhead = None
    peak_main_context = 0
    total_tool_calls = total_subagent_calls = 0
    worker_sessions = reviewer_sessions = 0
    reviewer_verdicts = {"PASS": 0, "FIX": 0, "OTHER": 0}
    info_token_check = {"matched": 0, "mismatched": 0, "diffs": []}

    for sid, data in sessions.items():
        info = data.get("info") or {}
        msgs = data.get("messages") or []
        is_root = sid == root_id
        s_agent = str(info.get("agent") or "").lower()
        s_role = "main" if is_root else (s_agent if s_agent in ("worker", "reviewer", "updater") else (s_agent or "subagent"))
        if s_role == "worker":
            worker_sessions += 1
        elif s_role == "reviewer":
            reviewer_sessions += 1

        s_tools, s_subs = count_tool_calls(msgs)
        total_tool_calls += s_tools
        total_subagent_calls += s_subs

        s_bucket = empty_bucket()
        prev_ctx = None
        pending_comp = None
        last_text = ""
        current_step_label = None
        user_idx = 0

        for m in msgs:
            mtype = m.get("type")
            m_time = (m.get("time") or {}).get("created") or (info.get("time") or {}).get("created") or 0
            half = step_half_for_time(m_time, step5_end_ms)

            if is_root and mtype == "user":
                user_idx += 1
                current_step_label = f"user#{user_idx}: {(m.get('text') or '').splitlines()[0][:55]}"

            if mtype == "compaction":
                toks = m.get("tokens") or {}
                cost = m.get("cost") or 0.0
                fam = model_family(m.get("model") or info.get("model"))
                if toks:
                    add_to_bucket(total, toks, cost, fam)
                    add_to_bucket(by_role["compaction"], toks, cost, fam)
                    add_to_bucket(by_model[fam], toks, cost, fam)
                    add_to_bucket(by_half[half], toks, cost, fam)
                    add_to_bucket(by_half_role[half]["compaction"], toks, cost, fam)
                    add_to_bucket(s_bucket, toks, cost, fam)
                comp_usd = calc_cost(toks, fam, PRICES) if toks else 0.0
                comp_rec = {
                    "session_id": sid,
                    "msg_id": m.get("id"),
                    "after_user": current_step_label,
                    "status": m.get("status"),
                    "reason": m.get("reason"),
                    "pre_ctx": prev_ctx,
                    "post_ctx": None,
                    "next_cache_write": None,
                    "comp_tokens": toks,
                    "comp_usd": round(comp_usd, 4),
                    "summary_chars": len(m.get("summary") or ""),
                    "has_recovery_line": "opencode session export" in (m.get("summary") or ""),
                }
                compactions.append(comp_rec)
                pending_comp = comp_rec
                continue

            if mtype == "assistant":
                toks = m.get("tokens") or {}
                cost = m.get("cost") or 0.0
                fam = model_family(m.get("model") or info.get("model"))
                ctx = (toks.get("input", 0) or 0) + ((toks.get("cache") or {}).get("read", 0) or 0) + ((toks.get("cache") or {}).get("write", 0) or 0)
                if is_root:
                    if turn1_static_overhead is None and ctx > 0:
                        turn1_static_overhead = ctx
                    if ctx > peak_main_context:
                        peak_main_context = ctx
                if pending_comp is not None and ctx > 0:
                    pending_comp["post_ctx"] = ctx
                    pending_comp["next_cache_write"] = (toks.get("cache") or {}).get("write", 0) or 0
                    pending_comp["drop_tokens"] = (pending_comp["pre_ctx"] or 0) - ctx
                    pending_comp["drop_pct"] = round(pending_comp["drop_tokens"] / pending_comp["pre_ctx"] * 100, 1) if pending_comp["pre_ctx"] else None
                    pending_comp = None
                prev_ctx = ctx

                add_to_bucket(total, toks, cost, fam)
                add_to_bucket(by_role[s_role], toks, cost, fam)
                add_to_bucket(by_model[fam], toks, cost, fam)
                add_to_bucket(by_half[half], toks, cost, fam)
                add_to_bucket(by_half_role[half][s_role], toks, cost, fam)
                add_to_bucket(s_bucket, toks, cost, fam)

                txt = extract_text(m)
                if txt:
                    last_text = txt

        it = info.get("tokens") or {}
        if it:
            ic = it.get("cache") or {}
            diff = {
                "input": s_bucket["input"] - (it.get("input", 0) or 0),
                "cache_read": s_bucket["cache_read"] - (ic.get("read", 0) or 0),
                "cache_write": s_bucket["cache_write"] - (ic.get("write", 0) or 0),
                "output": s_bucket["output"] - (it.get("output", 0) or 0),
                "reasoning": s_bucket["reasoning"] - (it.get("reasoning", 0) or 0),
            }
            if any(diff.values()):
                info_token_check["mismatched"] += 1
                info_token_check["diffs"].append({"session_id": sid, "diff": diff})
            else:
                info_token_check["matched"] += 1

        verdict = None
        if s_role == "reviewer":
            if re.search(r"VERDICT:\s*PASS", last_text, re.I):
                verdict = "PASS"
            elif re.search(r"VERDICT:\s*(FIX|FAIL|REVISE|CHANGES)", last_text, re.I):
                verdict = "FIX"
            else:
                verdict = "OTHER"
            reviewer_verdicts[verdict] += 1

        session_summaries.append({
            "id": sid, "parent_id": parent_map.get(sid) or info.get("parentID"),
            "role": s_role, "title": info.get("title"),
            "model": f"{(info.get('model') or {}).get('providerID', '')}/{(info.get('model') or {}).get('id', '')}",
            "tool_calls": s_tools, "verdict": verdict, **s_bucket,
        })

    return {
        "arm": arm_name, "root_session": root_id, "unique_sessions": len(sessions),
        "worker_sessions": worker_sessions, "reviewer_sessions": reviewer_sessions,
        "reviewer_verdicts": reviewer_verdicts, "total_tool_calls": total_tool_calls,
        "total_subagent_calls": total_subagent_calls,
        "turn1_static_overhead": turn1_static_overhead, "peak_main_context": peak_main_context,
        "compaction_count": len(compactions), "compactions": compactions,
        "wall_clock_total_sec": round(wall_total, 2),
        "h1_wall_sec": round(h1_wall, 2), "h2_wall_sec": round(h2_wall, 2),
        "steps": steps, "total": total, "by_role": dict(by_role), "by_model": dict(by_model),
        "by_half": by_half,
        "by_half_role": {k: dict(v) for k, v in by_half_role.items()},
        "info_token_check": info_token_check, "sessions": session_summaries,
    }


def fi(n): return f"{int(n):,}"
def fu(x): return f"${x:.2f}"


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--arm-a-session", required=True)
    ap.add_argument("--arm-b-session", required=True)
    ap.add_argument("--base-dir", required=True)
    args = ap.parse_args()

    base = Path(args.base_dir)
    a = parse_arm("v15.7 (Arm A)", args.arm_a_session, base / "exports" / "arm-a", base / "runs" / "arm-a-timings.jsonl")
    b = parse_arm("towel 20.0 (Arm B)", args.arm_b_session, base / "exports" / "arm-b", base / "runs" / "arm-b-timings.jsonl")
    (base / "results.json").write_text(json.dumps({"arm_a": a, "arm_b": b}, indent=2) + "\n")

    lines = [
        "# 10-Step Token, Cost & Compaction Benchmark: v15.7 vs towel 20.0",
        "",
        "Models: Main `claude-agent/opus`, Worker `claude-agent/sonnet`, Reviewer `claude-agent/opus`.",
        "Pricing note: `claude-agent` reports provider `cost: 0`; API-equiv USD uses Opus `$5/$6.25/$0.50/$25` and Sonnet `$3/$3.75/$0.30/$15` per 1M tokens (output+reasoning at output rate; Opus `$15/$75` shown as reference).",
        "",
        "## Headline comparison (all 10 steps)",
        "",
        "| Metric | v15.7 (Arm A) | towel 20.0 (Arm B) | Delta (B vs A) |",
        "| --- | ---: | ---: | ---: |",
    ]
    def row(label, va, vb, fmt=fi, pct=True):
        if isinstance(va, (int, float)) and isinstance(vb, (int, float)):
            d = vb - va
            p = f" ({d / va * 100:+.1f}%)" if (pct and va) else ""
            lines.append(f"| {label} | {fmt(va)} | {fmt(vb)} | {fmt(d)}{p} |")
        else:
            lines.append(f"| {label} | {va} | {vb} | - |")

    row("API-equiv USD (Opus $5/$25)", a["total"]["api_usd"], b["total"]["api_usd"], fu)
    row("API-equiv USD (Opus $15/$75 ref)", a["total"]["api_usd_opus_15_75"], b["total"]["api_usd_opus_15_75"], fu)
    row("Total tokens (all fields)", a["total"]["total_tokens"], b["total"]["total_tokens"])
    row("Uncached input tokens", a["total"]["input"], b["total"]["input"])
    row("Cache read tokens", a["total"]["cache_read"], b["total"]["cache_read"])
    row("Cache write tokens", a["total"]["cache_write"], b["total"]["cache_write"])
    row("Output tokens", a["total"]["output"], b["total"]["output"])
    row("Reasoning tokens", a["total"]["reasoning"], b["total"]["reasoning"])
    row("Turn-1 static overhead (prompt tok)", a["turn1_static_overhead"] or 0, b["turn1_static_overhead"] or 0)
    row("Peak main context (prompt tok)", a["peak_main_context"], b["peak_main_context"])
    row("Compactions", a["compaction_count"], b["compaction_count"], pct=False)
    row("Assistant+compaction turns", a["total"]["turns"], b["total"]["turns"])
    row("Tool calls (all sessions)", a["total_tool_calls"], b["total_tool_calls"])
    row("Unique workers / reviewers", f"{a['worker_sessions']} / {a['reviewer_sessions']}", f"{b['worker_sessions']} / {b['reviewer_sessions']}")
    row("Reviewer PASS / FIX / OTHER", f"{a['reviewer_verdicts']['PASS']} / {a['reviewer_verdicts']['FIX']} / {a['reviewer_verdicts']['OTHER']}", f"{b['reviewer_verdicts']['PASS']} / {b['reviewer_verdicts']['FIX']} / {b['reviewer_verdicts']['OTHER']}")
    row("Wall-clock total", a["wall_clock_total_sec"], b["wall_clock_total_sec"], lambda x: f"{x:.1f}s")
    row("Token check (matched / mismatched)", f"{a['info_token_check']['matched']} / {a['info_token_check']['mismatched']}", f"{b['info_token_check']['matched']} / {b['info_token_check']['mismatched']}")

    lines += ["", "## Compaction details (>=150k boundary)", "", "| Arm | Triggered after | Pre ctx | Post ctx | Drop | Next cache write | Comp USD | Summary chars | Recovery line |", "| --- | --- | ---: | ---: | ---: | ---: | ---: | ---: | :---: |"]
    for arm in (a, b):
        for c in arm["compactions"]:
            drop = f"{fi(c.get('drop_tokens', 0))} (-{c.get('drop_pct')}%)" if c.get("post_ctx") else "pending"
            lines.append(
                f"| {arm['arm']} | {c['after_user']} | {fi(c['pre_ctx'] or 0)} | {fi(c['post_ctx'] or 0)} | {drop} | {fi(c['next_cache_write'] or 0)} | {fu(c['comp_usd'])} | {fi(c['summary_chars'])} | {'yes' if c['has_recovery_line'] else 'no'} |"
            )

    lines += ["", "## Half-by-half split: Steps 1-5 vs Steps 6-10", "", "| Half | Metric | v15.7 (Arm A) | towel 20.0 (Arm B) | Delta (B vs A) |", "| --- | --- | ---: | ---: | ---: |"]
    for hkey, hlabel in (("h1", "Steps 1-5"), ("h2", "Steps 6-10")):
        ha, hb = a["by_half"][hkey], b["by_half"][hkey]
        lines.append(f"| {hlabel} | API USD ($5/$25) | {fu(ha['api_usd'])} | {fu(hb['api_usd'])} | {fu(hb['api_usd']-ha['api_usd'])} ({(hb['api_usd']-ha['api_usd'])/ha['api_usd']*100:+.1f}%) |")
        lines.append(f"| {hlabel} | Total tokens | {fi(ha['total_tokens'])} | {fi(hb['total_tokens'])} | {fi(hb['total_tokens']-ha['total_tokens'])} ({(hb['total_tokens']-ha['total_tokens'])/ha['total_tokens']*100:+.1f}%) |")
        lines.append(f"| {hlabel} | Wall-clock (s) | {a[hkey+'_wall_sec']:.1f}s | {b[hkey+'_wall_sec']:.1f}s | {b[hkey+'_wall_sec']-a[hkey+'_wall_sec']:+.1f}s |")

    for arm in (a, b):
        lines += ["", f"## Role split: {arm['arm']}", "", "| Role | Turns | Input | Cache read | Cache write | Output | Reasoning | API USD ($5/$25) |", "| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |"]
        for role in ("main", "worker", "reviewer", "compaction", "updater"):
            if role not in arm["by_role"]:
                continue
            r = arm["by_role"][role]
            lines.append(f"| {role} | {r['turns']} | {fi(r['input'])} | {fi(r['cache_read'])} | {fi(r['cache_write'])} | {fi(r['output'])} | {fi(r['reasoning'])} | {fu(r['api_usd'])} |")
        lines += ["", f"### Per-step wall-clock & context: {arm['arm']}", "", "| Step | Seconds | Pre-settle ctx | Comp seen | Exit | Head |", "| --- | ---: | ---: | :---: | ---: | --- |"]
        for s in arm["steps"]:
            lines.append(f"| {s['step']} | {s['seconds']:.1f} | {fi(s.get('pre_settle_ctx') or 0)} | {'yes' if s.get('compaction_seen') else 'no'} | {s['exit_code']} | `{s.get('head','')}` |")

    out = "\n".join(lines) + "\n"
    (base / "REPORT.md").write_text(out)
    print(out)


if __name__ == "__main__":
    main()
