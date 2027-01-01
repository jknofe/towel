#!/usr/bin/env python3
"""
towel.py - Minimal, native-harness coding agent setup.

"A towel is about the most massively useful thing an interstellar hitchhiker
can have."

Scaffolds a tiny project layer for Antigravity (agy), OpenCode (opencode), or
Claude Code (claude):
  AGENTS.md                     concise requirements-only instructions
  .towel/notes.md               private nested git repo for cross-session memory
  .towel/tools/probe.py         build/test/lint/doc detector for /towel-explore
  .towel/tools/notes_check.py   hub size, path, leaf, and --session checker
  .towel/tools/tasks_list.py    read-only TODO table and dependency tree
  <harness>/                    /towel, /towel-explore, /towel-review, /towel-task, agents, hooks

Re-running `towel -y` upgrades an existing scaffold cleanly: migrates legacy
`.ai/` to `.towel/` preserving full git history, keeps hand-filled notes,
tasks, GENERATED:project-context, `model:` lines, and custom config keys, and
moves dropped framework files into `.towel/.upgrade-backup/<old-version>/`
(or `.towel/.harness-backup/<old-harness>/` when switching harness).

Usage:
  towel                                           interactive setup
  towel --harness agy|opencode|claude -y          non-interactive / upgrade
  towel --models [--list]                         inspect models (probe-free)
  towel --models --worker M --reviewer M          set any provider/model string
  towel --models --worker inherit                 inherit session model
"""

import argparse
import subprocess
import sys
from pathlib import Path

from agentgen.const import (
    HARNESS_BACKUP_DIR,
    HARNESSES,
    TOOLS_DIR,
)
from agentgen.scaffold import detect_scaffold, read_stamp, scaffold

try:
    import readline  # noqa: F401
except ImportError:
    pass


def ask(text: str, default: str = "") -> str:
    if not sys.stdin.isatty():
        return default
    suffix = f" [{default}]" if default else " (Enter to skip)"
    try:
        return input(f"{text}{suffix}: ").strip() or default
    except EOFError:
        return default


def ask_choice(text: str, options: list, default: str) -> str:
    if not sys.stdin.isatty():
        return default
    print(f"{text}:")
    for i, opt in enumerate(options, 1):
        mark = "  (default)" if opt == default else ""
        print(f"  {i}) {opt}{mark}")
    while True:
        try:
            raw = input(f"Select [Enter = {default}]: ").strip().lower()
        except EOFError:
            return default
        if not raw:
            return default
        if raw.isdigit() and 1 <= int(raw) <= len(options):
            return options[int(raw) - 1]
        if raw in options:
            return raw
        print(f"  invalid choice: {raw}")


def write_debug_probe(root: Path) -> None:
    probe = root / TOOLS_DIR / "probe.py"
    try:
        r = subprocess.run([sys.executable, str(probe)],
                           capture_output=True, text=True, cwd=str(root))
    except OSError as e:
        print(f"warning: --debug-probe failed to run probe.py: {e}")
        return
    if r.returncode != 0 or not r.stdout.strip():
        print("warning: --debug-probe: probe.py failed: "
              + (r.stderr.strip() or f"exit {r.returncode}"))
        return
    (root / "PROBE.md").write_text(r.stdout, encoding="utf-8")
    print("wrote PROBE.md (debug inventory; delete or gitignore it)")


def cmd_towel(args) -> int:
    root = Path.cwd()

    if args.models:
        from agentgen.models import cmd_models
        return cmd_models(root, args)

    marker = root / "AGENTS.md"
    previous = read_stamp(root)
    if previous is None and marker.exists():
        detected = detect_scaffold(root)
        previous = ({"harness": detected[0], "project": detected[1]}
                    if detected else None)
    prev = previous or {}

    force = bool(args.yes)

    name = (args.name if args.name is not None
            else (prev.get("project") or root.name) if force
            else ask("Project name", prev.get("project") or root.name))
    desc = (args.description if args.description is not None
            else (prev.get("description") or "") if force
            else ask("Project description, one line",
                     prev.get("description") or ""))
    default_harness = prev.get("harness")
    if default_harness not in HARNESSES:
        default_harness = "agy"
    harness = (args.harness if args.harness
               else default_harness if force
               else ask_choice("Harness", HARNESSES, default_harness))

    switch_from = None
    upgrade_from = None

    if previous and previous.get("harness") not in (None, harness):
        switch_from = previous
        old_harness = previous["harness"]
        if not force:
            print(f"Existing scaffold uses {old_harness}.")
            print(f"Switching to {harness} moves retired {old_harness} files "
                  f"to {HARNESS_BACKUP_DIR}/{old_harness}/.")
            answer = ask(f"Switch harness {old_harness} -> {harness}? (y/N)", "n")
            if answer.lower() not in ("y", "yes"):
                print("Aborted; nothing was written.", file=sys.stderr)
                return 1
        force = True
    elif marker.exists():
        upgrade_from = previous
        if not force:
            answer = ask(
                "Scaffold exists. Regenerate towel files (notes, tasks, "
                "project context, and model choices are preserved)? (y/N)",
                "n",
            )
            force = answer.lower() in ("y", "yes")

    rc = scaffold(root, name, desc, harness, force,
                  switch_from=switch_from, upgrade_from=upgrade_from)
    if rc == 0 and args.debug_probe:
        write_debug_probe(root)
    return rc


def main() -> int:
    ap = argparse.ArgumentParser(
        description=__doc__,
        formatter_class=argparse.RawDescriptionHelpFormatter,
    )
    ap.add_argument("--name", help="project name (skip the prompt)")
    ap.add_argument("--description", "--desc", dest="description",
                    help="one-line project description (skip the prompt)")
    ap.add_argument("--harness", choices=HARNESSES,
                    help="target harness: agy, opencode, or claude")
    ap.add_argument("-y", "--yes", action="store_true",
                    help="regenerate/upgrade without prompting")
    ap.add_argument("--models", action="store_true",
                    help="show or set worker/reviewer models (probe-free)")
    ap.add_argument("--worker", metavar="MODEL",
                    help="with --models: any model string, or inherit/clear")
    ap.add_argument("--reviewer", metavar="MODEL",
                    help="with --models: any model string, or inherit/clear")
    ap.add_argument("--list", action="store_true",
                    help="with --models: list models from the harness")
    ap.add_argument("--debug-probe", action="store_true",
                    help="run probe.py after scaffolding and write PROBE.md")
    return cmd_towel(ap.parse_args())


if __name__ == "__main__":
    raise SystemExit(main())
