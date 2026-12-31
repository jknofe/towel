#!/usr/bin/env python3
"""Freshness check and session-start loader for `.towel/notes.md`.

Run:
  python3 .towel/tools/notes_check.py             # validate hub and leaves
  python3 .towel/tools/notes_check.py --session   # format hub for SessionStart
  python3 .towel/tools/notes_check.py --link [--quiet]  # Claude rule symlinks

Checks (default mode):
- `.towel/notes.md` over 100 lines or 8,000 bytes
- backticked relative repository paths that no longer exist
- hub links to missing leaves under `.towel/notes/`
- leaf files under `.towel/notes/` that no hub line links
- `paths:` frontmatter globs that match no file, and (on Claude Code)
  missing or stale symlinks under `.claude/rules/`

Prints one short line per finding. Exits 0 when clean, 1 when findings exist.
`--session` always exits 0 (fail open) and prints nothing for a missing or
untouched hub stub. `--link` maintains `.claude/rules/towel-notes-*.md`
symlinks on Claude Code (and removes legacy `ai-notes-*.md` links pointing
into `.towel/notes/` or `.ai/notes/`); on AGY and OpenCode it is a no-op.
Stdlib only.
"""
import json
import os
import re
import subprocess
import sys
from pathlib import Path

TOWEL = Path(__file__).resolve().parents[1]  # .towel/
FLAG = "❗"

NOTES_MAX_LINES = 100
NOTES_MAX_BYTES = 8000
NOTES_SESSION_FLAGS = 3
NOTES_CITES = 3

COMMENT_RE = re.compile(r"<!--.*?-->", re.S)
TICK_RE = re.compile(r"`([^`\n]+)`")
LINK_RE = re.compile(r"\]\(([^)\s]+)\)")
PATH_RE = re.compile(r"[\w.@+-]+(?:/[\w.@+-]+)*")
EXT_RE = re.compile(r"\.[A-Za-z][A-Za-z0-9]{0,7}$")

GONE_RE = re.compile(
    r"\b(?:no|not|never|none|without|removed|deleted|gone|dropped|retired|"
    r"replaced|former|formerly|legacy|old|was|were|will|would|planned|todo|"
    r"future|missing|fossil|obsolete|deprecated|earlier|previously|renamed|"
    r"moved|once|ex)\b", re.I)

WALK_LIMIT = 200000
WALK_SKIP = {".git", "node_modules", ".towel", ".ai", "__pycache__", ".venv",
             "venv"}

LINK_PREFIX = "towel-notes-"
LEGACY_LINK_PREFIX = "ai-notes-"
RULES_DIR = Path(".claude") / "rules"
BRACE_LIMIT = 1000


def stamp_harness():
    """The harness recorded in `.towel/towel.json` (or legacy stamp)."""
    for rel in ("towel.json", "agent/framework.json"):
        stamp = TOWEL / rel
        if stamp.is_file():
            try:
                data = json.loads(stamp.read_text(encoding="utf-8"))
                harness = data.get("harness")
                if isinstance(harness, str) and harness:
                    return harness
            except (OSError, ValueError, AttributeError):
                pass
    return None


def read_note(path):
    """(text, problem): file text, or None and one short reason."""
    try:
        raw = path.read_bytes()
    except OSError as e:
        return None, f"unreadable ({e.strerror or type(e).__name__})"
    if b"\0" in raw:
        return None, "not text (binary content), not checked"
    return raw.decode("utf-8", errors="replace"), None


def repo_files(root):
    """Every path under root as posix strings; None when tree is too large."""
    out = []
    for base, dirs, names in os.walk(root):
        dirs[:] = [d for d in dirs if d not in WALK_SKIP]
        rel = Path(base).relative_to(root).as_posix()
        rel = "" if rel == "." else rel + "/"
        out.extend(rel + n for n in names)
        out.extend(rel + d for d in dirs)
        if len(out) > WALK_LIMIT:
            return None
    return out


def cited_paths(text):
    """Backticked tokens that are plainly relative file paths."""
    out, fenced = [], False
    for line in COMMENT_RE.sub("", text).splitlines():
        if line.lstrip().startswith(("```", "~~~")):
            fenced = not fenced
            continue
        if fenced or GONE_RE.search(TICK_RE.sub("", line)):
            continue
        for tok in TICK_RE.findall(line):
            tok = re.sub(r":\d+(?::\d+)?$", "", tok.strip())
            if "/" not in tok or not PATH_RE.fullmatch(tok):
                continue
            parts = tok.split("/")
            if any(set(p) <= {"."} for p in parts) or not EXT_RE.search(parts[-1]):
                continue
            if "." in parts[0] and not parts[0].startswith("."):
                continue
            if tok not in out:
                out.append(tok)
    return out


def missing_paths(tokens, root, files):
    """Cited paths missing from disk, tails, and gitignored output."""
    out = []
    for tok in tokens:
        if (root / tok).exists():
            continue
        if any(f == tok or f.endswith("/" + tok) for f in files):
            continue
        try:
            code = subprocess.run(
                ["git", "-C", str(root), "check-ignore", "-q", "--", tok],
                capture_output=True, timeout=10).returncode
        except (OSError, subprocess.SubprocessError):
            code = 128
        if code == 1:
            out.append(tok)
    return out


def shown(items):
    head = ", ".join(f"`{i}`" for i in items[:NOTES_CITES])
    more = len(items) - NOTES_CITES
    return head + (f" (+{more} more)" if more > 0 else "")


def leaf_frontmatter(text):
    """(paths, problem, body) of a leaf with optional `paths:` frontmatter."""
    lines = text.split("\n")
    if not lines or lines[0].rstrip() != "---":
        return None, None, text
    for end in range(1, len(lines)):
        if lines[end].rstrip() == "---":
            break
    else:
        return None, None, text
    body = "\n".join(lines[end + 1:])
    inner = [ln.rstrip() for ln in lines[1:end] if ln.strip()]
    if not inner or inner[0] != "paths:":
        return None, "frontmatter holds something other than `paths:`", body
    paths = []
    for ln in inner[1:]:
        m = re.fullmatch(r"\s+-\s+(?:\"([^\"]+)\"|'([^']+)')", ln)
        if not m:
            return None, ("`paths:` must be a list of quoted globs, one "
                          "`  - \"glob\"` per line"), body
        paths.append(m.group(1) or m.group(2))
    return (paths or None), (None if paths else "`paths:` is empty"), body


def glob_regex(pattern):
    """Regexes for one `paths` glob matching Claude Code rules behavior."""
    out, queue = [], [pattern]
    while queue and len(out) < BRACE_LIMIT:
        pat = queue.pop(0)
        m = re.search(r"\{([^{}]*)\}", pat)
        if m:
            queue.extend(pat[:m.start()] + alt + pat[m.end():]
                         for alt in m.group(1).split(","))
        else:
            out.append(pat)
    regexes = []
    for pat in out:
        anchored = pat.startswith("/") or "/" in pat
        pat = pat.lstrip("/")
        rx, i = "", 0
        while i < len(pat):
            if pat.startswith("**/", i):
                rx += "(?:.*/)?"
                i += 3
            elif pat.startswith("**", i):
                rx += ".*"
                i += 2
            elif pat[i] == "*":
                rx += "[^/]*"
                i += 1
            elif pat[i] == "?":
                rx += "[^/]"
                i += 1
            else:
                rx += re.escape(pat[i])
                i += 1
        try:
            regexes.append(re.compile(("" if anchored else "(?:.*/)?") + rx))
        except re.error:
            pass
    return regexes


def glob_matches_nothing(pattern, files):
    return not any(rx.fullmatch(f) for rx in glob_regex(pattern)
                   for f in files)


def link_leaves():
    """({link name: leaf Path}, {rel: problem}) for leaves with `paths:`."""
    wanted, bad = {}, {}
    leaves_dir = TOWEL / "notes"
    if not leaves_dir.is_dir():
        return wanted, bad
    for p in sorted(leaves_dir.rglob("*.md")):
        if not p.is_file():
            continue
        text, _problem = read_note(p)
        if text is None:
            continue
        paths, problem, _body = leaf_frontmatter(text)
        rel = p.relative_to(leaves_dir).with_suffix("").as_posix()
        if problem:
            bad[p.relative_to(TOWEL).as_posix()] = problem
        elif paths:
            wanted[LINK_PREFIX + rel.replace("/", "--") + ".md"] = p
    return wanted, bad


def managed_links(rules, root):
    """Managed symlinks in `.claude/rules/` pointing into `.towel/notes/`."""
    out = {}
    if not rules.is_dir():
        return out
    notes = os.path.normpath(root / ".towel" / "notes")
    for p in sorted(rules.iterdir()):
        if (p.name.startswith(LINK_PREFIX) and p.name.endswith(".md")
                and p.is_symlink()):
            target = os.path.normpath(os.path.join(rules, os.readlink(p)))
            if target.startswith(notes + os.sep):
                out[p.name] = p
    return out


def legacy_links(rules, root):
    """Legacy `ai-notes-*.md` symlinks pointing into `.towel/notes/` or `.ai/notes/`."""
    out = []
    if not rules.is_dir():
        return out
    roots = [os.path.normpath(root / ".towel" / "notes"),
             os.path.normpath(root / ".ai" / "notes")]
    for p in sorted(rules.iterdir()):
        if (p.name.startswith(LEGACY_LINK_PREFIX) and p.name.endswith(".md")
                and p.is_symlink()):
            target = os.path.normpath(os.path.join(rules, os.readlink(p)))
            if any(target.startswith(r + os.sep) for r in roots):
                out.append(p)
    return out


def link_plan(root):
    """(create, retarget, remove, blocked) for `.claude/rules/`."""
    rules = root / RULES_DIR
    wanted, _bad = link_leaves()
    have = managed_links(rules, root)
    create, retarget, blocked = [], [], []
    for name, leaf in wanted.items():
        want = os.path.relpath(leaf, rules)
        if name in have:
            if os.readlink(have[name]) != want:
                retarget.append(name)
        elif os.path.lexists(rules / name):
            blocked.append(name)
        else:
            create.append(name)
    remove = [n for n in have if n not in wanted]
    return create, retarget, remove, blocked


def ensure_link_gitignore(root):
    """Ignore `.claude/rules/towel-notes-*.md` in host git checkouts."""
    if not (root / ".git").exists():
        return
    probe = f"{RULES_DIR.as_posix()}/{LINK_PREFIX}x.md"
    try:
        code = subprocess.run(["git", "-C", str(root), "check-ignore", "-q",
                               "--", probe], capture_output=True,
                              timeout=10).returncode
    except (OSError, subprocess.SubprocessError):
        return
    if code != 1:
        return
    line = f"{RULES_DIR.as_posix()}/{LINK_PREFIX}*.md"
    gi = root / ".gitignore"
    try:
        text = gi.read_text(encoding="utf-8") if gi.exists() else ""
        if line in [ln.strip() for ln in text.splitlines()]:
            return
        text = (text.rstrip("\n") + "\n" if text.strip() else "") + line + "\n"
        gi.write_text(text, encoding="utf-8")
        print(f"updated .gitignore (+ {line})")
    except OSError as e:
        print(f"notes_check --link: could not update .gitignore ({e.strerror})")


def notes_link(args=()):
    quiet = "--quiet" in args
    root = TOWEL.parent
    rules = root / RULES_DIR
    # Clean legacy ai-notes-* symlinks on any harness if left over from v15.x.
    stale_legacy = legacy_links(rules, root)
    for link in stale_legacy:
        try:
            link.unlink()
            print(f"unlinked legacy {RULES_DIR.as_posix()}/{link.name}")
        except OSError:
            pass
    harness = stamp_harness()
    if harness != "claude":
        if not quiet and not stale_legacy:
            print("notes_check --link: nothing to do, path-scoped loading is "
                  f"Claude Code only (harness: {harness or 'unknown'}); "
                  "other harnesses read leaves on demand.")
        return 0
    wanted, _bad = link_leaves()
    create, retarget, remove, blocked = link_plan(root)
    for name in blocked:
        print(f"notes_check --link: {RULES_DIR.as_posix()}/{name} exists and "
              "is not a link of this tool, left alone; rename the leaf.")
    try:
        for name in create + retarget:
            rules.mkdir(parents=True, exist_ok=True)
            link = rules / name
            if name in retarget:
                link.unlink()
            os.symlink(os.path.relpath(wanted[name], rules), link)
            print(f"{'linked' if name in create else 'relinked'} "
                  f"{RULES_DIR.as_posix()}/{name}")
        for name in remove:
            (rules / name).unlink()
            print(f"unlinked {RULES_DIR.as_posix()}/{name}")
    except (OSError, NotImplementedError, AttributeError) as e:
        print("notes_check --link: could not create symlinks here "
              f"({getattr(e, 'strerror', None) or type(e).__name__}); "
              "path-scoped loading skipped, leaves are read on demand.")
        return 0
    if wanted:
        ensure_link_gitignore(root)
    if not (create or retarget or remove or blocked or stale_legacy) and not quiet:
        print(f"notes_check --link: up to date ({len(wanted)} link"
              f"{'' if len(wanted) == 1 else 's'}).")
    return 0


def notes_findings():
    """[(kind, line)] for `.towel/notes.md` and leaves. Never raises."""
    try:
        return _notes_findings()
    except Exception as e:
        return [("skip", f"- {FLAG} notes: check failed "
                         f"({type(e).__name__}), not checked.")]


def _notes_findings():
    hub = TOWEL / "notes.md"
    leaves_dir = TOWEL / "notes"
    if not hub.is_file():
        return []
    out = []
    root = TOWEL.parent
    text, problem = read_note(hub)
    if text is None:
        return [("skip", f"- {FLAG} notes.md: {problem}.")]
    lines, size = len(text.splitlines()), len(text.encode("utf-8"))
    over = []
    if lines > NOTES_MAX_LINES:
        over.append(f"{lines} lines (cap {NOTES_MAX_LINES})")
    if size > NOTES_MAX_BYTES:
        over.append(f"{size} bytes (cap {NOTES_MAX_BYTES})")
    if over:
        out.append(("size", f"- {FLAG} notes.md: {' and '.join(over)}; the "
                    "hub is read whole, move topic clusters into "
                    "notes/<topic>.md."))
    leaves = {}
    if leaves_dir.is_dir():
        for p in sorted(leaves_dir.rglob("*.md")):
            if p.is_file():
                leaves[p.relative_to(TOWEL).as_posix()] = p
    linked = {m.split("#")[0].lstrip("./")
              for m in LINK_RE.findall(COMMENT_RE.sub("", text))}
    mentioned = {rel for rel in leaves if rel in text}
    gone = sorted(t for t in linked if t.startswith("notes/")
                  and t.endswith(".md") and t not in leaves)
    if gone:
        out.append(("leaf", f"- {FLAG} notes.md: links {shown(gone)}, which "
                    "does not exist."))
    for rel in sorted(leaves):
        if rel not in linked and rel not in mentioned:
            out.append(("orphan", f"- {FLAG} {rel}: no line of notes.md "
                        "links it."))
    files = None
    globs = {}
    for rel, body in [("notes.md", text)] + [
            (r, None) for r in sorted(leaves)]:
        if body is None:
            body, problem = read_note(leaves[rel])
            if body is None:
                out.append(("skip", f"- {FLAG} {rel}: {problem}."))
                continue
            globs[rel], _prob, body = leaf_frontmatter(body)
        tokens = cited_paths(body)
        if not tokens:
            continue
        if files is None:
            files = repo_files(root)
        if files is False or files is None:
            files = False
            continue
        gone = missing_paths(tokens, root, files)
        if gone:
            out.append(("path", f"- {FLAG} {rel}: cites {shown(gone)}, "
                        "which does not exist."))
    out.extend(_link_findings(root, globs))
    return out


def _link_findings(root, globs):
    out = []
    files = None
    for rel in sorted(globs):
        if not globs[rel]:
            continue
        if files is None:
            files = repo_files(root) or False
        if files is False:
            break
        dead = [g for g in globs[rel] if glob_matches_nothing(g, files)]
        if dead:
            out.append(("glob", f"- {FLAG} {rel}: `paths:` {shown(dead)} "
                        "matches no file."))
    if stamp_harness() != "claude":
        return out
    _wanted, bad = link_leaves()
    for rel, problem in sorted(bad.items()):
        out.append(("link", f"- {FLAG} {rel}: {problem}; not linked, so it "
                    "is read on demand only."))
    create, retarget, remove, blocked = link_plan(root)
    todo = create + retarget + remove
    if todo:
        out.append(("link", f"- {FLAG} {RULES_DIR.as_posix()}: "
                    f"{len(todo)} link(s) missing or stale "
                    f"({shown(todo)}); run `python3 .towel/tools/"
                    "notes_check.py --link`."))
    for name in blocked:
        out.append(("link", f"- {FLAG} {RULES_DIR.as_posix()}/{name}: a file "
                    "of yours holds the link's name; rename the leaf."))
    return out


def notes_session():
    """Format `.towel/notes.md` for SessionStart injection."""
    hub = TOWEL / "notes.md"
    if not hub.is_file():
        return 0
    text, _problem = read_note(hub)
    if text is None:
        return 0
    body = COMMENT_RE.sub("", text).strip()
    if not [ln for ln in body.splitlines() if ln.strip()
            and not ln.lstrip().startswith("# ")]:
        return 0
    lines = [ln.rstrip() for ln in body.splitlines()]
    kept, used, cut = [], 0, False
    for ln in lines:
        add = len(ln.encode("utf-8")) + 1
        if len(kept) >= NOTES_MAX_LINES or used + add > NOTES_MAX_BYTES:
            cut = True
            break
        kept.append(ln)
        used += add
    print("Project notes, `.towel/notes.md` (loaded at session start; leaves "
          "under `.towel/notes/` are read on demand):")
    print("\n".join(kept))
    if cut:
        print(f"[notes.md cut after {len(kept)} of {len(lines)} lines "
              f"(cap {NOTES_MAX_LINES} lines, {NOTES_MAX_BYTES} bytes); the "
              "rest is in `.towel/notes.md`.]")
    found = [line for kind, line in notes_findings()
             if not (cut and kind == "size")]
    if found:
        print("Notes check (python3 .towel/tools/notes_check.py):")
        print("\n".join(found[:NOTES_SESSION_FLAGS]))
        if len(found) > NOTES_SESSION_FLAGS:
            print(f"- ... and {len(found) - NOTES_SESSION_FLAGS} more.")
    return 0


def main(argv=None):
    args = sys.argv[1:] if argv is None else list(argv)
    if "--link" in args:
        try:
            return notes_link(args)
        except Exception as e:
            print(f"notes_check --link: failed ({type(e).__name__}), skipped.")
            return 0
    if "--session" in args:
        try:
            return notes_session()
        except Exception:
            return 0
    found = [line for _kind, line in notes_findings()]
    if found:
        print("\n".join(found))
    return 1 if found else 0


if __name__ == "__main__":
    raise SystemExit(main())
