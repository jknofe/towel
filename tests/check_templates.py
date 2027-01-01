#!/usr/bin/env python3
"""Template and generator invariants for towel v20.0.

Run: python3 tests/check_templates.py
"""
import ast
import json
import re
import sys
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO))

from agentgen import content, render  # noqa: E402
from agentgen.const import HARNESSES, SKILLS  # noqa: E402

failures = []


def fail(check, msg):
    failures.append(f"[{check}] {msg}")


def all_templates():
    return sorted(p.relative_to(render.TEMPLATES).as_posix()
                  for p in render.TEMPLATES.rglob("*") if p.is_file())


def rendered_artifacts():
    out = []
    for harness in HARNESSES:
        for name, desc, body in content.command_specs(harness, "$F"):
            out.append((f"{harness} skill:{name}", body))
            out.append((f"{harness} skill:{name} desc", desc))
        out.append((f"{harness} AGENTS.md",
                    content.render_agents_md("p", "d", harness)))
    out.append(("claude reviewer", content.render_reviewer_agent()))
    out.append(("claude worker", content.render_worker_agent()))
    out.append(("agy reviewer", content.render_agy_reviewer()))
    out.append(("agy worker", content.render_agy_worker()))
    out.append(("opencode reviewer", content.render_opencode_reviewer()))
    out.append(("opencode worker", content.render_opencode_worker()))
    out.append(("settings.json", content.render_settings_json()))
    out.append(("opencode config", content.render_opencode_config()))
    out.append(("agy hooks.json", content.render_agy_hooks_json()))
    out.append(("agy reviewer-hooks.json", content.render_agy_reviewer_hooks_json()))
    out.append(("agy worker-hooks.json", content.render_agy_worker_hooks_json()))
    out.append(("opencode plugin", content.render_opencode_plugin()))
    for fn in (
        "render_tool_probe",
        "render_tool_notes_check",
        "render_tool_tasks_list",
        "render_hook_git_guard",
        "render_hook_towel_repo_clean",
        "render_hook_notes_session",
        "render_hook_reviewer_guard",
        "render_hook_agy_model",
        "render_hook_agy_context_watch",
        "render_notes_stub",
    ):
        out.append((fn, getattr(content, fn)()))
    return out


def check_orphans():
    used = set()
    for path in (REPO / "agentgen").rglob("*.py"):
        for lit in re.findall(
            r'["\']([\w\-/{}]+\.(?:md|py|txt|json|yaml|js))["\']',
            path.read_text(),
        ):
            if "{harness}" in lit:
                used |= {lit.replace("{harness}", h) for h in HARNESSES}
            else:
                used.add(lit)
    for name in SKILLS:
        used.add(f"skills/{name}.md")
    for rel in all_templates():
        if rel not in used:
            fail("orphans", f"template never referenced: {rel}")


def check_slots():
    for label, text in rendered_artifacts():
        for m in re.findall(r"\$\{?([a-z_][a-z_0-9]*)\}?", text):
            fail("slots", f"{label}: unfilled slot ${m}")


def check_unfilled():
    for label, text in rendered_artifacts():
        if "${" in text:
            fail("unfilled", f"{label}: contains a literal ${{...}}")


def check_python():
    for fn in (
        "render_tool_probe",
        "render_tool_notes_check",
        "render_tool_tasks_list",
        "render_hook_git_guard",
        "render_hook_towel_repo_clean",
        "render_hook_notes_session",
        "render_hook_reviewer_guard",
        "render_hook_agy_model",
        "render_hook_agy_context_watch",
    ):
        try:
            ast.parse(getattr(content, fn)())
        except SyntaxError as e:
            fail("python", f"{fn} renders invalid Python: {e}")


def check_json():
    for label, fn in (
        ("settings.json", content.render_settings_json),
        ("opencode config", content.render_opencode_config),
        ("agy hooks.json", content.render_agy_hooks_json),
        ("agy reviewer-hooks.json", content.render_agy_reviewer_hooks_json),
        ("agy worker-hooks.json", content.render_agy_worker_hooks_json),
    ):
        try:
            json.loads(fn())
        except json.JSONDecodeError as e:
            fail("json", f"{label} invalid: {e}")


def check_register():
    for rel in all_templates():
        if "—" in render.load(rel):
            fail("register", f"em dash in template: {rel}")


def check_names():
    emitted = {
        h: {name for name, _d, _b in content.command_specs(h, "$F")}
        for h in HARNESSES
    }
    first = emitted[HARNESSES[0]]
    for h in HARNESSES[1:]:
        if emitted[h] != first:
            fail("names", f"{h} emits {sorted(emitted[h])}, "
                          f"{HARNESSES[0]} emits {sorted(first)}")


def check_no_stray_injections():
    for harness in HARNESSES:
        specs = content.command_specs(harness)
        if harness == "claude":
            files = content.render_skills(specs)
        elif harness == "opencode":
            files = content.render_opencode_commands(specs)
        else:
            files = content.render_agy_skills(specs)
        for fname, text in files.items():
            if "!`" in text:
                fail("injection", f"{harness} {fname}: unexpected !` shell injection")
            if harness == "opencode" and "$ARGUMENTS" not in text:
                fail("opencode", f"{fname}: missing $ARGUMENTS")
            if harness == "agy" and "$ARGUMENTS" in text:
                fail("agy", f"{fname}: literal $ARGUMENTS not expanded by AGY")


def check_budget():
    for harness in HARNESSES:
        text = content.render_agents_md("p", "d", harness)
        pre = text.split("<!-- BEGIN GENERATED")[0]
        words = len(pre.split())
        if words > 550:
            fail("budget", f"{harness} AGENTS.md is {words} words before the "
                           "generated section (max 550)")
    for label, text in rendered_artifacts():
        for retired in (
            "/task create", "/task do", "/task list",
            "/framework-update", "/framework-models",
            "tasks.py", "init_agent.py", "ai_repo_clean.py",
            "/context_watch.py", "llm-agent.js", ".github/prompts",
        ):
            if retired in text:
                fail("budget", f"{label}: still names retired {retired!r}")


def check_right_sizing():
    for harness in HARNESSES:
        text = " ".join(content.render_agents_md("p", "d", harness).split())
        if harness == "agy":
            if "native planner" not in text or "orchestrator" not in text:
                fail("right_sizing", f"{harness} missing native planner/orchestrator wording")
        else:
            if "native planner" in text or "orchestrator" in text:
                fail("right_sizing", f"{harness} should not contain native planner/orchestrator")
            if "edit-test-fix loop" not in text or "web/doc fetches" not in text:
                fail("right_sizing", f"{harness} missing concrete worker delegation triggers")
        for phrase in ("pre-read code", "waive review on code edits", "re-run passed checks", "On a feature branch"):
            if phrase not in text:
                fail("right_sizing", f"{harness} missing hands-off delegation guard: {phrase}")
        if "fresh `reviewer` session" not in text:
            fail("right_sizing", f"{harness} missing fresh reviewer session guidance")
    worker_text = " ".join((REPO / "templates/agents/worker.md").read_text(encoding="utf-8").split())
    if "On a feature branch (when the brief asks to commit), commit after checks and `VERDICT: PASS`." not in worker_text:
        fail("right_sizing", "worker.md missing feature-branch commit rule after checks and VERDICT: PASS")


def main():
    checks = (
        check_orphans,
        check_slots,
        check_unfilled,
        check_python,
        check_json,
        check_register,
        check_names,
        check_no_stray_injections,
        check_budget,
        check_right_sizing,
    )
    for check in checks:
        check()
    if failures:
        print(f"FAIL ({len(failures)})")
        for f in failures:
            print("  " + f)
        return 1
    print(f"ok: {len(all_templates())} templates, "
          f"{len(rendered_artifacts())} rendered artifacts, "
          f"{len(checks)} checks passed")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
