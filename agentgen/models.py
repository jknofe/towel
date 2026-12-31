"""Probe-free `towel --models`: inspect or set worker/reviewer models freely.

- **AGY:** stores exact `invoke_subagent` `Model` values in `.towel/towel.json`
  (`models` dict), enforced by `.agents/hooks/agy_model_hook.py` via PreToolUse
  `overwrite`. `.agents/agents/*.md` intentionally omits `model:` because AGY
  frontmatter rejects explicit model names and overrides `invoke_subagent`.
- **OpenCode / Claude Code:** writes any provider/model string directly to the
  `model:` frontmatter line (or removes it on `inherit`/`clear`/`none`/`-` so
  the subagent inherits the active session model).
"""
import json
import shutil
import subprocess
from pathlib import Path

from .const import (
    AGENT_FILES,
    AGY_SUBAGENT_MODELS,
    DEFAULT_MODELS,
    ROLES,
    TOWEL_JSON,
)
from .scaffold import detect_scaffold, read_stamp

CLEAR_WORDS = {"inherit", "clear", "none", "-"}


def current(path: Path) -> str:
    """Return the `model:` value of an agent file, or "" when omitted."""
    if not path.is_file():
        return ""
    text = path.read_text(encoding="utf-8")
    if not text.startswith("---\n"):
        return ""
    end = text.find("\n---", 3)
    if end == -1:
        return ""
    for line in text[4:end].splitlines():
        key, sep, value = line.partition(":")
        if sep and key.strip() == "model":
            return value.strip().strip("\"'")
    return ""


def current_agy_models(root: Path) -> dict:
    """Return AGY `{worker, reviewer}` models from `.towel/towel.json`."""
    stamp = read_stamp(root) or {}
    models = stamp.get("models")
    if isinstance(models, dict):
        return {r: str(models.get(r) or "inherit") for r in ROLES}
    return dict(DEFAULT_MODELS["agy"])


def with_model(text: str, value: str) -> str:
    """Set exactly one `model:` line right after `description:`."""
    if not text.startswith("---\n"):
        raise ValueError("agent file has no frontmatter")
    end = text.find("\n---", 3)
    head = [ln for ln in text[4:end].split("\n")
            if ln.partition(":")[0].strip() != "model"]
    at = next((i + 1 for i, ln in enumerate(head)
               if ln.partition(":")[0].strip() == "description"), len(head))
    head.insert(at, f"model: {value}")
    return "---\n" + "\n".join(head) + text[end:]


def without_model(text: str) -> str:
    """Remove any `model:` line from frontmatter."""
    if not text.startswith("---\n"):
        raise ValueError("agent file has no frontmatter")
    end = text.find("\n---", 3)
    head = [ln for ln in text[4:end].split("\n")
            if ln.partition(":")[0].strip() != "model"]
    return "---\n" + "\n".join(head) + text[end:]


def _resolve_harness(root: Path):
    stamp = read_stamp(root)
    if stamp and stamp.get("harness") in AGENT_FILES:
        return stamp["harness"]
    detected = detect_scaffold(root)
    if detected and detected[0] in AGENT_FILES:
        return detected[0]
    return None


def _list_models(harness: str):
    if harness == "opencode":
        exe = shutil.which("opencode") or str(Path.home() / ".opencode/bin/opencode")
        if exe and Path(exe).is_file():
            try:
                r = subprocess.run([exe, "models"], capture_output=True,
                                   text=True, timeout=20)
                if r.returncode == 0 and r.stdout.strip():
                    print(r.stdout.rstrip())
                    return 0
            except (OSError, subprocess.SubprocessError):
                pass
        print("(could not run `opencode models`; any provider/model string works)")
        return 0
    if harness == "agy":
        print("AGY invoke_subagent models (stored in .towel/towel.json):")
        for m in AGY_SUBAGENT_MODELS:
            print(f"  {m}")
        return 0
    print("Claude Code aliases: sonnet, opus, haiku (or any model ID accepted by your backend)")
    return 0


def _show(root: Path, harness: str):
    print(f"Models ({harness}):")
    if harness == "agy":
        models = current_agy_models(root)
        for role in ROLES:
            val = models.get(role) or "inherit"
            label = "(inherits active turn model)" if val == "inherit" else val
            print(f"  {role:8s}  {label:30s}  {TOWEL_JSON}")
        return
    for role in ROLES:
        path = root / AGENT_FILES[harness][role]
        val = current(path)
        label = val if val else "(inherits session model)"
        print(f"  {role:8s}  {label:30s}  {AGENT_FILES[harness][role]}")


def cmd_models(root: Path, args) -> int:
    harness = _resolve_harness(root)
    if not harness:
        print("No towel scaffold found in this directory. Run `towel` first.")
        return 1

    updates = {}
    for role in ROLES:
        val = getattr(args, role, None)
        if val is not None:
            updates[role] = val.strip()

    if not updates:
        _show(root, harness)
        if getattr(args, "list", False):
            print()
            _list_models(harness)
        return 0

    if harness == "agy":
        stamp_path = root / TOWEL_JSON
        if not stamp_path.is_file():
            print(f"Missing stamp file: {TOWEL_JSON}")
            return 1
        data = json.loads(stamp_path.read_text(encoding="utf-8"))
        models = current_agy_models(root)
        for role, val in updates.items():
            models[role] = ("inherit" if not val or val.lower() in CLEAR_WORDS
                            else val)
        data["models"] = models
        stamp_path.write_text(json.dumps(data, indent=2) + "\n", encoding="utf-8")
        _show(root, harness)
        if getattr(args, "list", False):
            print()
            _list_models(harness)
        return 0

    for role, val in updates.items():
        path = root / AGENT_FILES[harness][role]
        if not path.is_file():
            print(f"Missing agent file: {AGENT_FILES[harness][role]}")
            return 1
        text = path.read_text(encoding="utf-8")
        new_text = (without_model(text) if not val or val.lower() in CLEAR_WORDS
                    else with_model(text, val))
        path.write_text(new_text, encoding="utf-8")

    if harness == "opencode":
        exe = shutil.which("opencode") or str(Path.home() / ".opencode/bin/opencode")
        if exe and Path(exe).is_file():
            try:
                subprocess.run([exe, "reload"], cwd=root,
                               capture_output=True, text=True, timeout=15)
            except (OSError, subprocess.SubprocessError):
                pass

    _show(root, harness)
    if getattr(args, "list", False):
        print()
        _list_models(harness)
    return 0
