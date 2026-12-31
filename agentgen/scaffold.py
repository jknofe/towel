"""Writing a towel scaffold to disk, upgrading, switching, and migrating `.ai/`."""

import json
import re
import shutil
import subprocess
import sys
from pathlib import Path

from agentgen import content
from agentgen.const import *  # noqa: F403

_framework_paths: list = []


def write(path: Path, text: str, force: bool, created: list, skipped: list):
    """Write a towel-owned file; skip when present and force is False."""
    _framework_paths.append(path)
    if path.exists() and not force:
        skipped.append(path)
        return
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")
    created.append(path)


def write_owned(path: Path, stub: str, created: list, skipped: list,
                preserved: list):
    """Write user-owned content once; never overwrite hand-filled files."""
    if path.exists():
        if path.read_text(encoding="utf-8") == stub:
            skipped.append(path)
        else:
            preserved.append(path)
        return
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(stub, encoding="utf-8")
    created.append(path)


_TOWEL_CLAUDE_HOOK_MARKERS = (
    ".claude/hooks/git_guard.py",
    ".claude/hooks/towel_repo_clean.py",
    ".claude/hooks/notes_session.py",
    ".claude/hooks/reviewer_guard.py",
    ".claude/hooks/ai_repo_clean.py",
    ".towel/.current",
    ".ai/agent/task",
)


def _is_towel_claude_hook(cmd) -> bool:
    return isinstance(cmd, str) and any(
        m in cmd for m in _TOWEL_CLAUDE_HOOK_MARKERS
    )


def write_settings(path: Path, text: str, force: bool, created: list,
                   skipped: list):
    """Preserve user settings, permissions, and custom hooks in `.claude/settings.json`."""
    old = {}
    if path.is_file():
        try:
            parsed = json.loads(path.read_text(encoding="utf-8"))
            if isinstance(parsed, dict):
                old = parsed
        except (ValueError, AttributeError):
            old = {}
    data = json.loads(text)
    kept_mem = old.get("autoMemoryEnabled")
    if isinstance(kept_mem, bool):
        data["autoMemoryEnabled"] = kept_mem
    kept_env = old.get("env")
    if isinstance(kept_env, dict):
        merged_env = dict(data.get("env") or {})
        for k, v in kept_env.items():
            if isinstance(k, str) and isinstance(v, str):
                merged_env[k] = v
        data["env"] = merged_env

    old_perms = old.get("permissions")
    if isinstance(old_perms, dict):
        perms = data.setdefault("permissions", {})
        for k, v in old_perms.items():
            if k not in perms:
                perms[k] = v
        old_allow = old_perms.get("allow")
        if isinstance(old_allow, list):
            allow = perms.setdefault("allow", [])
            for entry in old_allow:
                if (isinstance(entry, str) and entry not in allow
                        and ".ai/" not in entry):
                    allow.append(entry)

    old_hooks = old.get("hooks")
    if isinstance(old_hooks, dict):
        hooks = data.setdefault("hooks", {})
        for event, groups in old_hooks.items():
            if not isinstance(event, str) or not isinstance(groups, list):
                continue
            user_groups = []
            for group in groups:
                if isinstance(group, dict) and isinstance(group.get("hooks"), list):
                    kept_handlers = [
                        h for h in group["hooks"]
                        if not (isinstance(h, dict)
                                and _is_towel_claude_hook(h.get("command")))
                    ]
                    if kept_handlers:
                        user_groups.append({**group, "hooks": kept_handlers})
                elif (isinstance(group, dict)
                      and not _is_towel_claude_hook(group.get("command"))):
                    user_groups.append(group)
            if user_groups:
                if event in hooks:
                    for ug in user_groups:
                        if ug not in hooks[event]:
                            hooks[event].append(ug)
                else:
                    hooks[event] = user_groups

    text = json.dumps(data, indent=2) + "\n"
    write(path, text, force, created, skipped)


def write_agy_hooks_json(path: Path, text: str, force: bool, created: list,
                         skipped: list):
    """Replace only the `towel` block in `.agents/hooks.json`; keep user blocks."""
    fresh = json.loads(text)
    merged = dict(fresh)
    if path.is_file():
        try:
            old = json.loads(path.read_text(encoding="utf-8"))
        except ValueError:
            old = None
        if isinstance(old, dict):
            for k, v in old.items():
                if k != "towel":
                    merged[k] = v
    write(path, json.dumps(merged, indent=2) + "\n", force, created, skipped)


def write_opencode_config(path: Path, text: str, force: bool, created: list,
                          skipped: list):
    """Merge user keys in `.opencode/opencode.json` across re-inits/upgrades.

    - Replaces legacy `.ai/notes.md` in `instructions` with `.towel/notes.md`
      while preserving all user entries in order.
    - Preserves `experimental` keys and ensures `subagent_depth >= 2`.
    - Drops legacy v15.4-v15.7 framework compaction blocks while preserving
      any custom user compaction policy.
    - Preserves every other top-level key (`model`, `provider`, MCP servers).
    """
    old = {}
    if path.is_file():
        try:
            old = json.loads(path.read_text(encoding="utf-8"))
        except ValueError:
            old = {}
        if not isinstance(old, dict):
            old = {}
    data = json.loads(text)

    kept = old.get("instructions")
    if isinstance(kept, list) and all(isinstance(e, str) for e in kept):
        remapped = []
        for entry in kept:
            new_entry = (NOTES_INSTRUCTION
                         if entry == LEGACY_NOTES_INSTRUCTION else entry)
            if new_entry not in remapped:
                remapped.append(new_entry)
        if NOTES_INSTRUCTION not in remapped:
            remapped.append(NOTES_INSTRUCTION)
        data["instructions"] = remapped

    exp = old.get("experimental")
    if isinstance(exp, dict):
        merged_exp = dict(exp)
        depth = exp.get("subagent_depth")
        if not (isinstance(depth, int) and not isinstance(depth, bool)
                and depth >= OPENCODE_SUBAGENT_DEPTH):
            merged_exp["subagent_depth"] = OPENCODE_SUBAGENT_DEPTH
        data["experimental"] = merged_exp

    compact = old.get("compaction")
    if isinstance(compact, dict) and compact not in OPENCODE_COMPACTION_LEGACY:
        data["compaction"] = compact

    for key, value in old.items():
        if key == "compaction":
            continue
        if key not in data:
            data[key] = value

    write(path, json.dumps(data, indent=2) + "\n", force, created, skipped)


def has_agents_import(text: str) -> bool:
    fenced = False
    for line in text.splitlines():
        if line.lstrip().startswith(("```", "~~~")):
            fenced = not fenced
            continue
        if fenced:
            continue
        line = re.sub(r"`[^`]*`", "", line)
        if re.search(r"(?<![\w/.@])" + re.escape(AGENTS_IMPORT) + r"(?![\w.])",
                     line):
            return True
    return False


def ensure_agents_import(root: Path) -> str:
    """Ensure Claude Code root `CLAUDE.md` imports `@AGENTS.md`."""
    target = root / "CLAUDE.md"
    agents = root / "AGENTS.md"
    if target.exists():
        if agents.exists() and target.resolve() == agents.resolve():
            return "unchanged"
        text = target.read_text(encoding="utf-8")
        if has_agents_import(text):
            return "unchanged"
        sep = "" if not text or text.endswith("\n") else "\n"
        target.write_text(text + sep + AGENTS_IMPORT + "\n", encoding="utf-8")
        return "appended"
    inner = root / ".claude" / "CLAUDE.md"
    if inner.is_file() and has_agents_import(
            inner.read_text(encoding="utf-8")):
        return "unchanged"
    target.write_text(AGENTS_IMPORT + "\n", encoding="utf-8")
    return "created"


def write_agent(path: Path, text: str, force: bool, created: list,
                skipped: list):
    """Preserve an existing `model:` line when regenerating an agent file."""
    from agentgen.models import current, with_model
    kept = current(path) if path.is_file() else ""
    write(path, with_model(text, kept) if kept else text,
          force, created, skipped)


def extract_generated(root: Path):
    """Recover an existing `GENERATED:project-context` section."""
    for rel in ("AGENTS.md", "CLAUDE.md"):
        path = root / rel
        if not path.exists():
            continue
        text = path.read_text(encoding="utf-8")
        begin = text.find("<!-- BEGIN GENERATED:project-context")
        if begin == -1:
            continue
        begin = text.find("-->", begin)
        end = text.find(GEN_END)
        if begin == -1 or end == -1 or end <= begin:
            continue
        body = text[begin + len("-->"):end].strip("\n")
        if body:
            return body
    return None


def render_towel_json(root: Path, name: str, harness: str,
                      desc: str = "", models: dict = None) -> str:
    files = sorted({str(p.relative_to(root)) for p in _framework_paths}
                   | {TOWEL_JSON})
    data = {
        "framework_version": FRAMEWORK_VERSION,
        "harness": harness,
        "project": name,
        "description": desc,
        "generated": TODAY,
        "towel_home": str(Path(__file__).resolve().parent.parent),
        "framework_files": files,
    }
    if harness == "agy":
        data["models"] = dict(models if models is not None
                              else DEFAULT_MODELS["agy"])
    return json.dumps(data, indent=2) + "\n"


def read_stamp(root: Path):
    """Read `.towel/towel.json`, falling back to legacy v15.x stamp locations."""
    for rel in (TOWEL_JSON, ".towel/agent/framework.json", LEGACY_FRAMEWORK_JSON):
        stamp = root / rel
        if not stamp.exists():
            continue
        try:
            recorded = json.loads(stamp.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            continue
        if isinstance(recorded, dict):
            return recorded
    return None


def migrate_legacy_ai(root: Path) -> bool:
    """Move legacy `.ai/` to `.towel/` wholesale, preserving `.git` history."""
    legacy = root / LEGACY_AI_DIR
    target = root / TOWEL_DIR
    if legacy.is_dir() and not target.exists():
        shutil.move(str(legacy), str(target))
        print("migrated  .ai/ -> .towel/ (notes, tasks, and git history preserved)")
        return True
    return False


def _remap_recorded(recorded: list) -> list:
    out = []
    for rel in recorded:
        if rel.startswith(LEGACY_AI_DIR + "/"):
            out.append(TOWEL_DIR + rel[len(LEGACY_AI_DIR):])
        else:
            out.append(rel)
    return out


def retire_dropped_files(root: Path, previous: dict, backup_dir: Path) -> list:
    """Move previously recorded framework files no longer emitted into backup."""
    recorded = _remap_recorded(previous.get("framework_files") or [])
    written = {str(p.relative_to(root)) for p in _framework_paths}
    ignore = {TOWEL_JSON}
    retired = []
    for rel in sorted(set(recorded) - written - ignore):
        src = root / rel
        if not src.is_file():
            continue
        dest = backup_dir / rel
        dest.parent.mkdir(parents=True, exist_ok=True)
        shutil.move(str(src), str(dest))
        retired.append(rel)
    _prune_empty_dirs(root, retired)
    return retired


def retire_harness_files(root: Path, previous: dict, old_harness: str) -> tuple:
    backup_rel = Path(HARNESS_BACKUP_DIR) / old_harness
    retired = retire_dropped_files(root, previous, root / backup_rel)
    left = []
    for entry in HARNESS_ENTRY_PATHS.get(old_harness, []):
        path = root / entry
        if path.is_file():
            left.append(entry)
        elif path.is_dir():
            left += sorted(str(f.relative_to(root)) for f in path.rglob("*")
                           if f.is_file())
    return retired, left, backup_rel


def _prune_empty_dirs(root: Path, moved: list):
    parents = {(root / rel).parent for rel in moved}
    for path in sorted(parents, key=lambda p: len(p.parts), reverse=True):
        while path != root and path.is_dir() and not any(path.iterdir()):
            path.rmdir()
            path = path.parent


def run_git(args: list, cwd: Path) -> subprocess.CompletedProcess:
    return subprocess.run(["git", *args], cwd=cwd, capture_output=True, text=True)


def ensure_gitignore(root: Path):
    """Add `.towel/` to host `.gitignore` when inside a git checkout."""
    if not (root / ".git").exists():
        return
    gitignore = root / ".gitignore"
    lines = (gitignore.read_text(encoding="utf-8").splitlines()
             if gitignore.exists() else [])
    if any(line.strip().lstrip("/").rstrip("/") == TOWEL_DIR for line in lines):
        return
    text = "\n".join(lines).rstrip("\n")
    text = (text + "\n" if text else "") + f"{TOWEL_DIR}/\n"
    gitignore.write_text(text, encoding="utf-8")
    print(f"updated   {gitignore.relative_to(root)} (+ {TOWEL_DIR}/)")


def ensure_towel_gitignore(root: Path):
    """Keep backup snapshots and external scratch out of `.towel/.git`."""
    towel_dir = root / TOWEL_DIR
    if not towel_dir.is_dir():
        return
    gi = towel_dir / ".gitignore"
    lines = gi.read_text(encoding="utf-8").splitlines() if gi.exists() else []
    have = {line.strip().rstrip("/") for line in lines}
    add = [e for e in ("external/", ".current", ".upgrade-backup/", ".harness-backup/")
           if e.rstrip("/") not in have]
    if not add:
        return
    text = "\n".join(lines).rstrip("\n")
    text = (text + "\n" if text else "") + "\n".join(add) + "\n"
    gi.write_text(text, encoding="utf-8")
    print(f"updated   {TOWEL_DIR}/.gitignore (+ {', '.join(add)})")


def link_notes(root: Path):
    """Keep Claude `.claude/rules/towel-notes-*.md` symlinks synced."""
    tool = root / TOOLS_DIR / "notes_check.py"
    if not tool.is_file():
        return
    try:
        res = subprocess.run([sys.executable, str(tool), "--link", "--quiet"],
                             cwd=root, capture_output=True, text=True,
                             timeout=60)
    except (OSError, subprocess.SubprocessError) as e:
        print(f"notes_check --link: skipped ({type(e).__name__})")
        return
    for line in res.stdout.splitlines():
        print(line)
    if res.returncode != 0:
        print("notes_check --link: failed, skipped")


def towel_commit(root: Path, message: str):
    """Track `.towel/` in its own nested git repo."""
    towel_dir = root / TOWEL_DIR
    if not towel_dir.is_dir():
        return
    if shutil.which("git") is None:
        print("warning: git not found; .towel changes not committed")
        return
    if not (towel_dir / ".git").exists():
        r = run_git(["init"], towel_dir)
        if r.returncode != 0:
            print(f"warning: git init failed in .towel: {r.stderr.strip()}")
            return
        print("initialized git repo in .towel/")
    run_git(["add", "-A"], towel_dir)
    if run_git(["diff", "--cached", "--quiet"], towel_dir).returncode == 0:
        return
    r = run_git(["commit", "-m", message], towel_dir)
    if r.returncode != 0:
        print("warning: commit in .towel failed: "
              + (r.stderr.strip() or r.stdout.strip()))
    else:
        print(f"committed in .towel: {message}")


def report(root: Path, created: list, skipped: list, preserved: list):
    for p in created:
        print(f"created   {p.relative_to(root)}")
    for p in skipped:
        print(f"skipped   {p.relative_to(root)} (exists)")
    for p in preserved:
        print(f"preserved {p.relative_to(root)} (hand-filled, not overwritten)")


def detect_scaffold(root: Path):
    """Detect existing towel/legacy scaffold as (harness, name) or None."""
    agents = root / "AGENTS.md"
    if not agents.exists():
        return None
    if (root / AGY_DIR / "hooks.json").exists() or (root / AGY_DIR / "agents").exists():
        harness = "agy"
    elif (root / OPENCODE_DIR / "commands").exists():
        harness = "opencode"
    elif (root / ".claude").exists():
        harness = "claude"
    else:
        return None
    name = root.name
    for line in agents.read_text(encoding="utf-8", errors="replace").splitlines()[:3]:
        if line.startswith("# Agent:"):
            name = line.split(":", 1)[1].strip() or name
            break
    return harness, name


def scaffold(root: Path, name: str, desc: str, harness: str,
             force: bool, commit_message: str = None,
             switch_from: dict = None, upgrade_from: dict = None) -> int:
    """Write a minimal towel v20.0 scaffold for `agy`, `opencode`, or `claude`."""
    created, skipped, preserved = [], [], []
    _framework_paths.clear()

    migrated = migrate_legacy_ai(root)

    # User-owned notes hub: never overwritten once modified.
    write_owned(root / TOWEL_DIR / "notes.md", content.render_notes_stub(),
                created, skipped, preserved)

    # Deterministic tools.
    write(root / TOOLS_DIR / "probe.py", content.render_tool_probe(),
          force, created, skipped)
    write(root / TOOLS_DIR / "notes_check.py",
          content.render_tool_notes_check(), force, created, skipped)
    write(root / TOOLS_DIR / "tasks_list.py",
          content.render_tool_tasks_list(), force, created, skipped)

    # Instructions file (preserves GENERATED:project-context).
    generated = extract_generated(root)
    write(root / "AGENTS.md",
          content.render_agents_md(name, desc, harness, generated),
          force, created, skipped)

    if harness == "agy":
        agy = root / AGY_DIR
        for rel, body in content.render_agy_skills(
                content.command_specs(harness)).items():
            write(agy / "skills" / rel, body, force, created, skipped)
        write(agy / "agents" / "reviewer.md",
              content.render_agy_reviewer(), force, created, skipped)
        write(agy / "agents" / "worker.md",
              content.render_agy_worker(), force, created, skipped)
        write(agy / "hooks" / "git_guard.py",
              content.render_hook_git_guard(), force, created, skipped)
        write(agy / "hooks" / "towel_repo_clean.py",
              content.render_hook_towel_repo_clean(), force, created, skipped)
        write(agy / "hooks" / "notes_session.py",
              content.render_hook_notes_session(), force, created, skipped)
        write(agy / "hooks" / "reviewer_guard.py",
              content.render_hook_reviewer_guard(), force, created, skipped)
        write(agy / "hooks" / "agy_model_hook.py",
              content.render_hook_agy_model(), force, created, skipped)
        write(agy / "hooks" / "agy_context_watch.py",
              content.render_hook_agy_context_watch(), force, created, skipped)
        write(agy / "hooks" / "reviewer-hooks.json",
              content.render_agy_reviewer_hooks_json(), force, created, skipped)
        write(agy / "hooks" / "worker-hooks.json",
              content.render_agy_worker_hooks_json(), force, created, skipped)
        write_agy_hooks_json(agy / "hooks.json",
                             content.render_agy_hooks_json(),
                             force, created, skipped)
    elif harness == "opencode":
        oc = root / OPENCODE_DIR
        for fname, body in content.render_opencode_commands(
                content.command_specs(harness, "$ARGUMENTS")).items():
            write(oc / "commands" / fname, body, force, created, skipped)
        write_agent(oc / "agents" / "reviewer.md",
                    content.render_opencode_reviewer(), force, created, skipped)
        write_agent(oc / "agents" / "worker.md",
                    content.render_opencode_worker(), force, created, skipped)
        write(oc / "plugins" / "towel.js",
              content.render_opencode_plugin(), force, created, skipped)
        write(oc / "hooks" / "git_guard.py",
              content.render_hook_git_guard(), force, created, skipped)
        write(oc / "hooks" / "towel_repo_clean.py",
              content.render_hook_towel_repo_clean(), force, created, skipped)
        write_opencode_config(oc / "opencode.json",
                              content.render_opencode_config(),
                              force, created, skipped)
    else:
        for rel, body in content.render_skills(
                content.command_specs(harness, "$ARGUMENTS")).items():
            write(root / ".claude" / "skills" / rel, body,
                  force, created, skipped)
        write_agent(root / ".claude" / "agents" / "reviewer.md",
                    content.render_reviewer_agent(), force, created, skipped)
        write_agent(root / ".claude" / "agents" / "worker.md",
                    content.render_worker_agent(), force, created, skipped)
        write(root / ".claude" / "hooks" / "git_guard.py",
              content.render_hook_git_guard(), force, created, skipped)
        write(root / ".claude" / "hooks" / "towel_repo_clean.py",
              content.render_hook_towel_repo_clean(), force, created, skipped)
        write(root / ".claude" / "hooks" / "notes_session.py",
              content.render_hook_notes_session(), force, created, skipped)
        write(root / ".claude" / "hooks" / "reviewer_guard.py",
              content.render_hook_reviewer_guard(), force, created, skipped)
        write_settings(root / ".claude" / "settings.json",
                       content.render_settings_json(), force, created, skipped)
        how = ensure_agents_import(root)
        if how != "unchanged":
            created.append(root / "CLAUDE.md")

    # Retire dropped files before writing the new stamp.
    retired, left_behind, backup = [], [], None
    if switch_from:
        retired, left_behind, backup = retire_harness_files(
            root, switch_from, switch_from.get("harness") or "unknown")
    elif upgrade_from and force:
        old_ver = upgrade_from.get("framework_version") or "legacy"
        backup = Path(UPGRADE_BACKUP_DIR) / old_ver
        retired = retire_dropped_files(root, upgrade_from, root / backup)

    # Version stamp last. Preserve user-configured AGY subagent models on re-init.
    existing_stamp = read_stamp(root)
    agy_models = None
    if harness == "agy":
        if (existing_stamp and existing_stamp.get("harness") == "agy"
                and isinstance(existing_stamp.get("models"), dict)):
            agy_models = existing_stamp["models"]
        else:
            agy_models = dict(DEFAULT_MODELS["agy"])
    write(root / TOWEL_JSON,
          render_towel_json(root, name, harness, desc, models=agy_models),
          force, created, skipped)

    ensure_gitignore(root)
    ensure_towel_gitignore(root)
    link_notes(root)

    if switch_from:
        commit_message = commit_message or (
            f"towel: switch {switch_from.get('harness')} -> {harness}"
            + (" (migrated .ai -> .towel)" if migrated else "")
        )
    elif upgrade_from and force:
        old_ver = upgrade_from.get("framework_version") or "legacy"
        commit_message = commit_message or (
            f"towel: upgrade {old_ver} -> {FRAMEWORK_VERSION}"
            + (" (migrated .ai -> .towel)" if migrated else "")
        )
    towel_commit(root, commit_message or f"towel: scaffold ({name})")

    report(root, created, skipped, preserved)
    for rel in retired:
        print(f"retired   {rel} (moved to {backup}/)")
    if switch_from:
        old_harness = switch_from.get("harness")
        print(f"\nSwitched harness: {old_harness} -> {harness}.")
        if left_behind:
            print("Left in place (not framework-owned): "
                  + ", ".join(left_behind))
    entry = {"agy": AGY_DIR, "opencode": OPENCODE_DIR, "claude": ".claude"}[harness]
    print(f"\n.towel: notes.md  |  AGENTS.md + {entry}"
          f"  |  project: {name}  |  harness: {harness}"
          f"  |  v{FRAMEWORK_VERSION}")
    if (harness == "agy" and isinstance(agy_models, dict)
            and "Neon" in str(agy_models.get("reviewer") or "")):
        print("tip: AGY reviewer defaults to Gemini Neon (High); "
              "without Neon access, run: towel --models --reviewer inherit")
    return 0
