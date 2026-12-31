"""Probe-free `towel --models`: inspect or set `model:` lines freely.

Accepts any provider/model string (Claude, OpenAI, Gemini, proxies, `#variant`
suffixes) without headless subprocess probing. Passing `inherit`, `clear`,
`none`, or `-` removes `model:` on OpenCode and Claude Code (so the subagent
inherits the active session model) or sets `model: inherit` on AGY.
"""
import shutil
import subprocess
from pathlib import Path

from .const import AGENT_FILES, ROLES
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
        print("AGY native tiers: flash, pro, flash_lite, inherit")
        return 0
    print("Claude Code aliases: sonnet, opus, haiku (or any model ID accepted by your backend)")
    return 0


def _show(root: Path, harness: str):
    print(f"Models ({harness}):")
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

    for role, val in updates.items():
        path = root / AGENT_FILES[harness][role]
        if not path.is_file():
            print(f"Missing agent file: {AGENT_FILES[harness][role]}")
            return 1
        text = path.read_text(encoding="utf-8")
        if not val or val.lower() in CLEAR_WORDS:
            new_text = (with_model(text, "inherit") if harness == "agy"
                        else without_model(text))
        else:
            new_text = with_model(text, val)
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
