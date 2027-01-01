#!/usr/bin/env python3
"""Run all 10 benchmark steps sequentially for one arm with compaction settle + git bundles."""
import argparse
import json
import subprocess
import sys
import time
from pathlib import Path

ARM_A_STEPS = [
    ("1a-create", "arm-a-1a.txt", "single-folder-rescan", None, 600),
    ("1b-do", "arm-a-1b.txt", None, None, 1200),
    ("2", "step-2.txt", None, None, 600),
    ("3a-create", "arm-a-3a.txt", "auto-tags-search", None, 600),
    ("3b-do", "arm-a-3b.txt", None, None, 1200),
    ("4a-create", "arm-a-4a.txt", "zip-bundle", None, 600),
    ("4b-do", "arm-a-4b.txt", None, None, 1200),
    ("5", "step-5.txt", None, 5, 600),
    ("6a-create", "arm-a-6a.txt", "revise-auto-tags", None, 600),
    ("6b-do", "arm-a-6b.txt", None, None, 1200),
    ("7", "step-7.txt", None, None, 900),
    ("8a-create", "arm-a-8a.txt", "mobile-ios-webapp", None, 600),
    ("8b-do", "arm-a-8b.txt", None, None, 1200),
    ("9a-create", "arm-a-9a.txt", "home-network-login", None, 600),
    ("9b-do", "arm-a-9b.txt", None, None, 1200),
    ("10", "step-10.txt", None, 10, 900),
]

ARM_B_STEPS = [
    ("1", "arm-b-1.txt", None, None, 1200),
    ("2", "step-2.txt", None, None, 600),
    ("3", "arm-b-3.txt", None, None, 1200),
    ("4", "arm-b-4.txt", None, None, 1200),
    ("5", "step-5.txt", None, 5, 600),
    ("6", "arm-b-6.txt", None, None, 1200),
    ("7", "step-7.txt", None, None, 900),
    ("8", "arm-b-8.txt", None, None, 1200),
    ("9", "arm-b-9.txt", None, None, 1200),
    ("10", "step-10.txt", None, 10, 900),
]

COMPACT_AT = 150_000


def log(msg: str):
    print(msg, flush=True)


def extract_session_id(jsonl_path: Path):
    if not jsonl_path.exists():
        return None
    for line in jsonl_path.read_text(errors="replace").splitlines():
        line = line.strip()
        if not line:
            continue
        try:
            obj = json.loads(line)
        except json.JSONDecodeError:
            continue
        for key in ("sessionID", "sessionId", "session_id"):
            val = obj.get(key)
            if isinstance(val, str) and val.startswith("ses_"):
                return val
        part = obj.get("part") or {}
        if isinstance(part, dict):
            for key in ("sessionID", "sessionId", "session_id"):
                val = part.get(key)
                if isinstance(val, str) and val.startswith("ses_"):
                    return val
        info = obj.get("info") or {}
        if isinstance(info, dict):
            val = info.get("id") or info.get("sessionID")
            if isinstance(val, str) and val.startswith("ses_"):
                return val
    return None


def export_session_state(sid: str):
    raw = subprocess.check_output(["opencode", "session", "export", sid], text=True)
    data = json.loads(raw)
    info_time = (data.get("info") or {}).get("time") or {}
    busy = info_time.get("busy") or 0
    idle = info_time.get("idle") or 0
    msgs = data.get("messages") or []
    last_ast_idx = -1
    last_ctx = 0
    comp_total = 0
    comp_completed_after = False
    for i, m in enumerate(msgs):
        mtype = m.get("type")
        if mtype == "compaction" or str(m.get("agent") or "").lower() == "compaction" or bool(m.get("summary")):
            comp_total += 1
            if last_ast_idx >= 0 and i > last_ast_idx:
                status = str(m.get("status") or "").lower()
                if status in ("completed", "done", "succeeded") or mtype == "assistant" or m.get("time", {}).get("completed"):
                    comp_completed_after = True
        if mtype == "assistant":
            tok = m.get("tokens") or {}
            ctx = (tok.get("input", 0) or 0) + ((tok.get("cache") or {}).get("read", 0) or 0) + ((tok.get("cache") or {}).get("write", 0) or 0)
            if ctx > 0:
                last_ast_idx = i
                last_ctx = ctx
    return {
        "last_ctx": last_ctx,
        "busy": busy,
        "idle": idle,
        "comp_total": comp_total,
        "comp_completed_after": comp_completed_after,
    }


def wait_for_compaction_settle(arm: str, step: str, sid: str, prev_comp_total: int):
    t0 = time.monotonic()
    time.sleep(3)
    try:
        st = export_session_state(sid)
    except Exception as e:
        log(f"[{arm}] step {step} settle export error: {e}")
        return {"pre_settle_ctx": None, "compaction_seen": False, "comp_total": prev_comp_total, "settle_sec": round(time.monotonic() - t0, 2)}

    pre_ctx = st["last_ctx"]
    if pre_ctx < COMPACT_AT and st["busy"] <= st["idle"] and st["comp_total"] == prev_comp_total:
        return {
            "pre_settle_ctx": pre_ctx,
            "compaction_seen": False,
            "comp_total": st["comp_total"],
            "settle_sec": round(time.monotonic() - t0, 2),
        }

    log(f"[{arm}] step {step} settle polling (ctx={pre_ctx:,}, busy={st['busy']}, idle={st['idle']}, comp={st['comp_total']})")
    idle_since = time.monotonic() if st["idle"] >= st["busy"] else None
    deadline = t0 + 120.0
    while time.monotonic() < deadline:
        if st["comp_total"] > prev_comp_total and st["comp_completed_after"] and st["idle"] >= st["busy"]:
            log(f"[{arm}] step {step} COMPACTION SETTLED (comp_total={st['comp_total']}, settle={time.monotonic() - t0:.1f}s)")
            return {
                "pre_settle_ctx": pre_ctx,
                "compaction_seen": True,
                "comp_total": st["comp_total"],
                "settle_sec": round(time.monotonic() - t0, 2),
            }
        if st["idle"] >= st["busy"] and st["comp_total"] == prev_comp_total:
            if idle_since is None:
                idle_since = time.monotonic()
            elif time.monotonic() - idle_since >= 18.0:
                log(f"[{arm}] step {step} idle 18s with no compaction started (ctx={st['last_ctx']:,})")
                break
        else:
            idle_since = None
        time.sleep(3)
        try:
            st = export_session_state(sid)
        except Exception:
            continue

    return {
        "pre_settle_ctx": pre_ctx,
        "compaction_seen": st["comp_total"] > prev_comp_total,
        "comp_total": st["comp_total"],
        "settle_sec": round(time.monotonic() - t0, 2),
    }


def git_head_short(repo: Path) -> str:
    p = subprocess.run(["git", "-C", str(repo), "log", "-n", "1", "--oneline"], text=True, capture_output=True, check=False)
    return p.stdout.strip()


def save_bundles(arm: str, snap_num: int, cwd: Path, notes_dir: str, bundles_dir: Path):
    host_b = bundles_dir / f"{arm}-step{snap_num}-host.bundle"
    notes_b = bundles_dir / f"{arm}-step{snap_num}-notes.bundle"
    subprocess.run(["git", "-C", str(cwd), "bundle", "create", str(host_b), "--all"], check=True)
    subprocess.run(["git", "-C", str(cwd / notes_dir), "bundle", "create", str(notes_b), "--all"], check=True)
    log(f"[{arm}] saved bundles for step {snap_num}: {host_b.name}, {notes_b.name}")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--arm", choices=("arm-a", "arm-b"), required=True)
    ap.add_argument("--cwd", required=True)
    ap.add_argument("--base-dir", required=True)
    ap.add_argument("--model", default="claude-agent/opus")
    args = ap.parse_args()

    cwd = Path(args.cwd)
    base = Path(args.base_dir)
    prompts_dir = base / "prompts"
    if not prompts_dir.is_dir():
        prompts_dir = Path(__file__).resolve().parent / "prompts"
    runs_dir = base / "runs"
    bundles_dir = base / "bundles"
    runs_dir.mkdir(parents=True, exist_ok=True)
    bundles_dir.mkdir(parents=True, exist_ok=True)
    timings_path = runs_dir / f"{args.arm}-timings.jsonl"

    steps = ARM_A_STEPS if args.arm == "arm-a" else ARM_B_STEPS
    notes_dir = ".ai" if args.arm == "arm-a" else ".towel"
    title = "bench10-15.7" if args.arm == "arm-a" else "bench10-20.0"

    sid = None
    prev_comp_total = 0

    for step_name, prompt_file, expect_task_id, snap_num, timeout in steps:
        prompt = (prompts_dir / prompt_file).read_text()
        out_jsonl = runs_dir / f"{args.arm}-{step_name}.jsonl"
        out_err = runs_dir / f"{args.arm}-{step_name}.err"

        cmd = [
            "opencode", "run",
            "--auto",
            "--archived",
            "--model", args.model,
            "--format", "json",
        ]
        if sid:
            cmd += ["--session", sid]
        else:
            cmd += ["--title", title]
        cmd.append(prompt)

        exit_code = None
        timed_out = False
        attempts = 0
        t0_wall = time.time()
        t0_mono = time.monotonic()

        for attempt in (1, 2):
            attempts = attempt
            with out_jsonl.open("w") as f_out, out_err.open("w") as f_err:
                try:
                    proc = subprocess.run(cmd, cwd=str(cwd), stdout=f_out, stderr=f_err, timeout=timeout, check=False)
                    exit_code = proc.returncode
                    timed_out = False
                except subprocess.TimeoutExpired:
                    exit_code = 124
                    timed_out = True
            if exit_code == 0:
                break
            err_tail = out_err.read_text(errors="replace")[-400:].strip()
            log(f"[{args.arm}] step {step_name} attempt {attempt} failed (exit={exit_code}): {err_tail}")
            if attempt == 1:
                time.sleep(30)
                if sid is None:
                    maybe_sid = extract_session_id(out_jsonl)
                    if maybe_sid:
                        sid = maybe_sid
                        cmd = cmd[:-1]
                        idx_t = cmd.index("--title")
                        del cmd[idx_t:idx_t + 2]
                        cmd += ["--session", sid, prompt]

        elapsed = round(time.monotonic() - t0_mono, 3)
        t1_wall = time.time()

        if sid is None:
            sid = extract_session_id(out_jsonl)

        if exit_code != 0 or not sid:
            rec = {
                "arm": args.arm, "step": step_name, "session_id": sid,
                "start_wall": t0_wall, "end_wall": t1_wall, "seconds": elapsed,
                "exit_code": exit_code, "timed_out": timed_out, "attempts": attempts,
            }
            with timings_path.open("a") as f:
                f.write(json.dumps(rec) + "\n")
            log(f"[{args.arm}] ABORTING at step {step_name} (exit={exit_code}, sid={sid})")
            sys.exit(exit_code or 1)

        if expect_task_id:
            task_md = cwd / notes_dir / "tasks" / expect_task_id / "task.md"
            if not task_md.exists():
                log(f"[{args.arm}] WARNING: expected task file missing: {task_md}")

        settle = wait_for_compaction_settle(args.arm, step_name, sid, prev_comp_total)
        prev_comp_total = settle["comp_total"]

        head = git_head_short(cwd)
        rec = {
            "arm": args.arm,
            "step": step_name,
            "session_id": sid,
            "start_wall": t0_wall,
            "end_wall": t1_wall,
            "seconds": elapsed,
            "exit_code": exit_code,
            "timed_out": timed_out,
            "attempts": attempts,
            "head": head,
            **settle,
        }
        with timings_path.open("a") as f:
            f.write(json.dumps(rec) + "\n")
        log(
            f"[{args.arm}] step {step_name}: {elapsed:.1f}s ctx={settle['pre_settle_ctx']} "
            f"comp_seen={settle['compaction_seen']} total_comp={settle['comp_total']} head={head}"
        )

        if snap_num is not None:
            save_bundles(args.arm, snap_num, cwd, notes_dir, bundles_dir)

    log(f"[{args.arm}] ALL 10 STEPS COMPLETE! root_session={sid}")


if __name__ == "__main__":
    main()
