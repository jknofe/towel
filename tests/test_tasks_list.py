#!/usr/bin/env python3
"""Tests for `.towel/tools/tasks_list.py` (lightweight TODO table & tree).

Run: python3 tests/test_tasks_list.py
"""
import datetime
import subprocess
import sys
import tempfile
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO))
from agentgen import content  # noqa: E402

FAILS = []
N = [0]


def check(cond, msg):
    N[0] += 1
    if not cond:
        FAILS.append(msg)


def setup_project():
    root = Path(tempfile.mkdtemp())
    tool = root / ".towel/tools/tasks_list.py"
    tool.parent.mkdir(parents=True)
    tool.write_text(content.render_tool_tasks_list(), encoding="utf-8")
    return root


def run_tool(root, *args):
    return subprocess.run(
        [sys.executable, str(root / ".towel/tools/tasks_list.py"), *args],
        capture_output=True, text=True,
    )


def put(root, rel, text):
    p = root / rel
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(text, encoding="utf-8")


def main():
    root = setup_project()

    # Empty tasks dir.
    r = run_tool(root)
    check(r.returncode == 0 and "No live tasks. (0 archived)" in r.stdout, r.stdout)

    # Nested v15.7 task, flat task, stale in-progress, blocked, done-with-unchecked, archived.
    old_date = (datetime.date.today() - datetime.timedelta(days=20)).isoformat()
    today = datetime.date.today().isoformat()
    put(root, ".towel/tasks/abc-1/task.md",
        f"---\nid: abc-1\ntitle: Add dark mode\nstatus: in-progress\nupdated: {old_date}\n---\n"
        "## Done when\n- [x] theme toggle\n- [ ] persist choice\n")
    put(root, ".towel/tasks/flat-todo.md",
        f"---\nid: flat-todo\ntitle: Fix typo\nstatus: planned\nupdated: {today}\ndepends: abc-1\n---\n"
        "## Done when\n- [ ] fixed\n")
    put(root, ".towel/tasks/wait-api/task.md",
        f"---\nid: wait-api\ntitle: Wire API\nstatus: blocked\nblocked: needs token\nupdated: {today}\n---\n")
    put(root, ".towel/tasks/ship-it/task.md",
        f"---\nid: ship-it\ntitle: Ship v1\nstatus: done\nupdated: {today}\n---\n"
        "## Done when\n- [x] tests\n- [ ] docs\n")
    put(root, ".towel/tasks/_archive/old-1/task.md", "---\nid: old-1\nstatus: done\n---\n")
    put(root, ".towel/tasks/_archive/old-2.md", "---\nid: old-2\nstatus: done\n---\n")
    put(root, ".towel/.current", "task: abc-1\n")

    r = run_tool(root)
    out = r.stdout
    check(r.returncode == 0, f"list exit 0: {r.stderr}")
    check("`abc-1` 👉" in out, f"pointer shown: {out}")
    check("1/2" in out and "0/1" in out, f"done-when ratios: {out}")
    check("4 live, 2 archived" in out and "/goal do <id>" in out, f"footer: {out}")
    check("`wait-api` blocked: needs token" in out, f"blocked flag: {out}")
    check("`abc-1` in-progress, untouched 20d" in out, f"stale flag: {out}")
    check("`ship-it` done with 1 unchecked Done-when item(s)" in out, f"done flag: {out}")
    check(out.index("`abc-1`") < out.index("`wait-api`") < out.index("`flat-todo`") < out.index("`ship-it`"),
          f"status order wrong: {out}")

    # Tree with dependency, unknown dep, and cycle.
    put(root, ".towel/tasks/missing-dep.md",
        "---\nid: missing-dep\ntitle: Orphan\nstatus: planned\ndepends: ghost-9\n---\n")
    put(root, ".towel/tasks/cyc-a.md",
        "---\nid: cyc-a\ntitle: A\nstatus: planned\ndepends: cyc-b\n---\n")
    put(root, ".towel/tasks/cyc-b.md",
        "---\nid: cyc-b\ntitle: B\nstatus: planned\ndepends: cyc-a\n---\n")
    r = run_tool(root, "tree")
    tout = r.stdout
    check(r.returncode == 0, f"tree exit 0: {r.stderr}")
    check("abc-1 👉: Add dark mode" in tout and "└── 📋 flat-todo: Fix typo" in tout, tout)
    check("`missing-dep` depends on unknown task `ghost-9`" in tout, tout)
    check("dependency cycle involving" in tout, tout)

    # Bad subcommand exits 2.
    check(run_tool(root, "bogus").returncode == 2, "unknown subcommand exits 2")

    if FAILS:
        for m in FAILS:
            print(f"FAIL {m}")
        return 1
    print(f"ok: tasks list, {N[0]} checks passed")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
