#!/usr/bin/env python3
"""Read-only TODO list and dependency tree for `.towel/tasks/`.

Run:
  python3 .towel/tools/tasks_list.py        # markdown table (default)
  python3 .towel/tools/tasks_list.py list   # markdown table
  python3 .towel/tools/tasks_list.py tree   # dependency tree from `depends:`

Reads both nested `.towel/tasks/<id>/task.md` (v15.7 compatible) and flat
`.towel/tasks/<id>.md`. Archived entries under `.towel/tasks/_archive/` are
counted, not listed. Highlights the task named in `.towel/.current` and flags
blocked, stale (>14 days in-progress), and done-with-unchecked tasks.
Stdlib only.
"""
import datetime
import re
import sys
from pathlib import Path

TOWEL = Path(__file__).resolve().parents[1]
TASKS = TOWEL / "tasks"

STATUS_ORDER = {"in-progress": 0, "blocked": 1, "planned": 2, "done": 3}
STATUS_ICON = {
    "in-progress": "🔄",
    "blocked": "⛔",
    "planned": "📋",
    "done": "✅",
}
POINTER = "👉"
FLAG = "❗"
STALE_DAYS = 14


def frontmatter(text):
    """Parse simple `key: value` YAML frontmatter lines."""
    if not text.startswith("---\n"):
        return {}
    end = text.find("\n---", 3)
    if end == -1:
        return {}
    out = {}
    for line in text[4:end].splitlines():
        if not line.strip() or line.lstrip().startswith(("#", "-")):
            continue
        key, sep, value = line.partition(":")
        if sep:
            out[key.strip()] = value.strip().strip("\"'")
    return out


def section(text, heading):
    """Return text under `## <heading>` until the next `## ` heading."""
    m = re.search(rf"^##\s+{re.escape(heading)}\s*$", text, re.M)
    if not m:
        return ""
    rest = text[m.end():]
    nxt = re.search(r"^##\s+", rest, re.M)
    return rest[:nxt.start()] if nxt else rest


def checkbox_counts(text, heading):
    body = section(text, heading)
    done = len(re.findall(r"^\s*-\s*\[[xX]\]", body, re.M))
    todo = len(re.findall(r"^\s*-\s*\[\s\]", body, re.M))
    return done, done + todo


def current_task_id():
    ptr = TOWEL / ".current"
    if not ptr.is_file():
        return ""
    try:
        for line in ptr.read_text(encoding="utf-8", errors="replace").splitlines():
            key, sep, value = line.partition(":")
            if sep and key.strip() == "task":
                return value.strip()
    except OSError:
        pass
    return ""


def parse_depends(raw):
    if not raw:
        return []
    cleaned = raw.strip().strip("[]")
    return [part.strip().strip("\"'") for part in cleaned.split(",") if part.strip()]


def load_tasks():
    """Return (live_tasks, archived_count)."""
    if not TASKS.is_dir():
        return [], 0
    archived = 0
    archive_dir = TASKS / "_archive"
    if archive_dir.is_dir():
        for entry in sorted(archive_dir.iterdir()):
            if entry.name.startswith("."):
                continue
            if entry.is_dir() and (entry / "task.md").is_file():
                archived += 1
            elif entry.is_file() and entry.suffix == ".md":
                archived += 1

    tasks = []
    for entry in sorted(TASKS.iterdir()):
        if entry.name.startswith(("_", ".")):
            continue
        if entry.is_dir():
            path = entry / "task.md"
            fallback_id = entry.name
        elif entry.is_file() and entry.suffix == ".md":
            path = entry
            fallback_id = entry.stem
        else:
            continue
        if not path.is_file():
            continue
        try:
            text = path.read_text(encoding="utf-8", errors="replace")
        except OSError:
            continue
        fm = frontmatter(text)
        tid = fm.get("id") or fallback_id
        status = (fm.get("status") or "planned").lower()
        if status not in STATUS_ORDER:
            status = "planned"
        done, total = checkbox_counts(text, "Done when")
        tasks.append({
            "id": tid,
            "title": fm.get("title") or tid,
            "status": status,
            "updated": fm.get("updated") or "",
            "blocked": fm.get("blocked") or "",
            "depends": parse_depends(fm.get("depends") or ""),
            "done": done,
            "total": total,
            "path": path.relative_to(TOWEL).as_posix(),
        })
    tasks.sort(key=lambda t: (STATUS_ORDER.get(t["status"], 9), t["id"].lower()))
    return tasks, archived


def age_days(date_str):
    try:
        dt = datetime.date.fromisoformat(date_str[:10])
    except ValueError:
        return None
    return (datetime.date.today() - dt).days


def format_flags(tasks):
    out = []
    for t in tasks:
        if t["status"] == "blocked":
            why = f": {t['blocked']}" if t["blocked"] else ""
            out.append(f"- {FLAG} `{t['id']}` blocked{why}")
        elif t["status"] == "in-progress" and t["updated"]:
            age = age_days(t["updated"])
            if age is not None and age > STALE_DAYS:
                out.append(f"- {FLAG} `{t['id']}` in-progress, untouched {age}d")
        elif t["status"] == "done" and t["total"] > t["done"]:
            out.append(f"- {FLAG} `{t['id']}` done with {t['total'] - t['done']} unchecked Done-when item(s)")
    return out


def cmd_list():
    tasks, archived = load_tasks()
    active = current_task_id().lower()
    if not tasks:
        print(f"No live tasks. ({archived} archived)")
        return 0
    print("| ID | Status | Title | Done | Updated |")
    print("|---|---|---|---|---|")
    for t in tasks:
        mark = f" {POINTER}" if active and t["id"].lower() == active else ""
        icon = STATUS_ICON[t["status"]]
        ratio = f"{t['done']}/{t['total']}" if t["total"] else "-"
        title = t["title"].replace("|", "\\|")
        print(f"| `{t['id']}`{mark} | {icon} {t['status']} | {title} | {ratio} | {t['updated'] or '-'} |")
    print()
    print(f"{len(tasks)} live, {archived} archived. Work inline: `do <id>` or `/goal do <id>`.")
    flags = format_flags(tasks)
    if flags:
        print()
        print("\n".join(flags))
    return 0


def cmd_tree():
    tasks, archived = load_tasks()
    active = current_task_id().lower()
    if not tasks:
        print(f"No live tasks. ({archived} archived)")
        return 0

    by_id = {t["id"].lower(): t for t in tasks}
    children = {k: [] for k in by_id}
    parents = {k: [] for k in by_id}
    unknown = []

    for t in tasks:
        tid = t["id"].lower()
        for dep in t["depends"]:
            key = dep.lower()
            if key in by_id:
                children[key].append(tid)
                parents[tid].append(key)
            else:
                unknown.append((t["id"], dep))

    for k in children:
        children[k].sort()

    roots = sorted(k for k, ps in parents.items() if not ps)
    # Include cycle-only components if no node in the cycle has external roots.
    seen = set()

    def label(tid):
        t = by_id[tid]
        mark = f" {POINTER}" if active and tid == active else ""
        return f"{STATUS_ICON[t['status']]} {t['id']}{mark}: {t['title']}"

    lines = [TOWEL.parent.name]
    cycles = []

    def walk(tid, prefix, is_last, stack):
        branch = "└── " if is_last else "├── "
        if tid in stack:
            cycles.append(by_id[tid]["id"])
            lines.append(f"{prefix}{branch}{by_id[tid]['id']} (cycle)")
            return
        lines.append(f"{prefix}{branch}{label(tid)}")
        if tid in seen:
            return
        seen.add(tid)
        kids = children[tid]
        child_prefix = prefix + ("    " if is_last else "│   ")
        for i, kid in enumerate(kids):
            walk(kid, child_prefix, i == len(kids) - 1, stack | {tid})

    # Render ordered roots first, then any unvisited cycle nodes.
    ordered_roots = list(roots)
    for tid in sorted(by_id):
        if tid not in ordered_roots and not any(r in parents[tid] for r in ordered_roots):
            ordered_roots.append(tid)

    # Walk roots, adding any remaining unvisited cycle member after.
    pending = list(roots)
    emitted = []
    while pending or len(seen) < len(by_id):
        if not pending:
            leftover = sorted(k for k in by_id if k not in seen)
            pending.append(leftover[0])
        cur = pending.pop(0)
        if cur in seen:
            continue
        emitted.append(cur)
        # Mark reachable nodes to know whether more entries follow.
        stack_explore = [cur]
        while stack_explore:
            node = stack_explore.pop()
            if node in seen:
                continue
            seen.add(node)
            stack_explore.extend(children[node])

    seen.clear()
    for i, root_id in enumerate(emitted):
        walk(root_id, "", i == len(emitted) - 1, set())

    print("\n".join(lines))
    print()
    print(f"{len(tasks)} live, {archived} archived.")
    for tid, dep in unknown:
        print(f"- {FLAG} `{tid}` depends on unknown task `{dep}`")
    for cid in sorted(set(cycles)):
        print(f"- {FLAG} dependency cycle involving `{cid}`")
    return 0


def main(argv=None):
    args = sys.argv[1:] if argv is None else list(argv)
    if args and args[0] == "tree":
        return cmd_tree()
    if args and args[0] not in ("list",):
        print(f"Usage: python3 {Path(__file__).name} [list|tree]", file=sys.stderr)
        return 2
    return cmd_list()


if __name__ == "__main__":
    raise SystemExit(main())
