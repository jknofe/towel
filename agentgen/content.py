"""Thin render_* entry points backed by templates under `templates/`."""

import json

from agentgen import render
from agentgen.const import *  # noqa: F403


def _entry_note(harness: str) -> str:
    if harness == "agy":
        return f"packaged as Agent Skills under `{AGY_DIR}/skills/`"
    if harness == "opencode":
        return f"exposed as commands under `{OPENCODE_DIR}/commands/`"
    return "packaged as Agent Skills under `.claude/skills/`"


def render_agents_md(project_name: str, description: str = "",
                     harness: str = "agy",
                     generated_body: str = None) -> str:
    if generated_body is None:
        seed = f"{description}\n" if description else ""
        generated_body = (f"{seed}<!-- Populated by /towel-explore. "
                          "Do not edit by hand. -->")
    hook_note = render.load(f"instructions/fragments/{harness}/hook-note.md")
    right_sizing = render.load(
        f"instructions/fragments/{harness}/right-sizing.md"
    ).strip()
    return render.fill(
        "instructions/agents.md",
        ask_tool=ASK_TOOL[harness],
        entry_note=_entry_note(harness),
        gen_begin=GEN_BEGIN,
        gen_end=GEN_END,
        generated_body=generated_body,
        hook_note=hook_note,
        project_name=project_name,
        right_sizing=right_sizing,
    )


def render_notes_stub() -> str:
    return render.fill("config/notes-stub.md")


def _split_frontmatter(raw: str):
    if not raw.startswith("---\n"):
        raise ValueError("template missing frontmatter")
    end = raw.index("\n---\n", 3)
    header = raw[4:end]
    body = raw[end + 5:]
    for line in header.splitlines():
        if line.startswith("description:"):
            return line[len("description:"):].strip(), body
    raise ValueError("template frontmatter has no description")


def command_specs(harness: str, arg_focus: str = "$ARGUMENTS") -> list:
    hook_offer = render.load(f"skills/fragments/{harness}/hook-offer.md")
    specs = []
    for name in SKILLS:
        raw = render.load(f"skills/{name}.md")
        desc, body = _split_frontmatter(raw)
        body = render.render(
            body,
            tools_dir=TOOLS_DIR,
            arg_focus=arg_focus,
            hook_offer=hook_offer,
        )
        specs.append((name, desc, body))
    return specs


def render_skills(specs) -> dict:
    """Claude Code Agent Skills: `.claude/skills/<name>/SKILL.md`."""
    out = {}
    for name, desc, body in specs:
        hint = ARG_HINTS.get(name)
        hint_line = f'argument-hint: "{hint}"\n' if hint else ""
        out[f"{name}/SKILL.md"] = (
            "---\n"
            f"name: {name}\n"
            f'description: "{desc}"\n'
            f"{hint_line}"
            "disable-model-invocation: true\n"
            f"effort: {SKILL_EFFORT[name]}\n"
            "---\n"
            f"{body}"
        )
    return out


def render_agy_skills(specs) -> dict:
    """Antigravity Agent Skills: `.agents/skills/<name>/SKILL.md`."""
    out = {}
    for name, desc, body in specs:
        out[f"{name}/SKILL.md"] = (
            "---\n"
            f"name: {name}\n"
            f'description: "{desc}"\n'
            "---\n"
            f"{body}"
        )
    return out


def render_opencode_commands(specs) -> dict:
    """OpenCode commands: `.opencode/commands/<name>.md`."""
    return {
        f"{name}.md": f'---\ndescription: "{desc}"\n---\n{body}'
        for name, desc, body in specs
    }


REVIEWER_DESC = (
    "Adversarial fresh-context read-only review of a diff against the stated "
    "goal, constraints, covering tests, and .towel/notes.md gotchas."
)
WORKER_DESC = (
    "Focused worker subagent for context-heavy investigations, log triage, "
    "and bounded multi-step changes from a self-contained brief."
)


def render_reviewer_agent() -> str:
    return render.fill(
        "agents/reviewer.md",
        desc=REVIEWER_DESC,
        max_turns=ROLE_TURNS["reviewer"],
        project_dir="$CLAUDE_PROJECT_DIR",
    )


def render_worker_agent() -> str:
    return render.fill(
        "agents/worker.md",
        desc=WORKER_DESC,
        max_turns=ROLE_TURNS["worker"],
        project_dir="$CLAUDE_PROJECT_DIR",
    )


def render_agy_reviewer() -> str:
    """AGY reviewer agent (no `model:` key so `agy_model_hook.py` pins it)."""
    _desc, body = _split_frontmatter(render_reviewer_agent())
    return (
        "---\n"
        "name: reviewer\n"
        f'description: "{REVIEWER_DESC}"\n'
        "subagent: true\n"
        "mainAgent: false\n"
        "tools:\n"
        "  - read_file\n"
        "  - run_command\n"
        "  - send_message\n"
        "hooks:\n"
        '  - "../hooks/reviewer-hooks.json"\n'
        "---\n"
        f"{body}"
    )


def render_agy_worker() -> str:
    """AGY worker agent (no `model:` key so `agy_model_hook.py` pins it)."""
    _desc, body = _split_frontmatter(render_worker_agent())
    return (
        "---\n"
        "name: worker\n"
        f'description: "{WORKER_DESC}"\n'
        "subagent: true\n"
        "mainAgent: false\n"
        "tools:\n"
        "  - read_file\n"
        "  - edit_file\n"
        "  - write_file\n"
        "  - run_command\n"
        "  - invoke_subagent\n"
        "  - send_message\n"
        "hooks:\n"
        '  - "../hooks/worker-hooks.json"\n'
        "---\n"
        f"{body}"
    )


def render_opencode_reviewer() -> str:
    _desc, body = _split_frontmatter(render_reviewer_agent())
    return (
        "---\n"
        f'description: "{REVIEWER_DESC}"\n'
        "mode: subagent\n"
        f"steps: {ROLE_TURNS['reviewer']}\n"
        "permissions:\n"
        '  - { action: "*", resource: "*", effect: deny }\n'
        '  - { action: read, resource: "*", effect: allow }\n'
        '  - { action: read, resource: "*.env", effect: ask }\n'
        '  - { action: read, resource: "*.env.*", effect: ask }\n'
        '  - { action: read, resource: "*.env.example", effect: allow }\n'
        '  - { action: glob, resource: "*", effect: allow }\n'
        '  - { action: grep, resource: "*", effect: allow }\n'
        '  - { action: external_directory, resource: "*", effect: allow }\n'
        + "".join(
            f'  - {{ action: shell, resource: "{cmd}", effect: allow }}\n'
            f'  - {{ action: shell, resource: "{cmd} *", effect: allow }}\n'
            for cmd in REVIEWER_SHELL
        )
        + "---\n"
        f"{body}"
    )


def render_opencode_worker() -> str:
    _desc, body = _split_frontmatter(render_worker_agent())
    return (
        "---\n"
        f'description: "{WORKER_DESC}"\n'
        "mode: subagent\n"
        f"steps: {ROLE_TURNS['worker']}\n"
        "permissions:\n"
        '  - { action: subagent, resource: "*", effect: deny }\n'
        '  - { action: subagent, resource: "reviewer", effect: allow }\n'
        "---\n"
        f"{body}"
    )


def render_tool_probe() -> str:
    return render.load("tools/probe.py")


def render_tool_notes_check() -> str:
    return render.load("tools/notes_check.py")


def render_tool_tasks_list() -> str:
    return render.load("tools/tasks_list.py")


def render_hook_git_guard() -> str:
    return render.load("hooks/git_guard.py")


def render_hook_towel_repo_clean() -> str:
    return render.load("hooks/towel_repo_clean.py")


def render_hook_notes_session() -> str:
    return render.load("hooks/notes_session.py")


def render_hook_reviewer_guard() -> str:
    return render.load("hooks/reviewer_guard.py")


def render_hook_agy_model() -> str:
    return render.load("hooks/agy_model_hook.py")


def render_hook_agy_context_watch() -> str:
    return render.load("hooks/agy_context_watch.py")


def render_opencode_plugin() -> str:
    return render.load("hooks/opencode_plugin.js")


def render_agy_hooks_json() -> str:
    """Workspace hooks (`.agents/hooks.json`); commands run with cwd=.agents/."""
    hooks = {
        "towel": {
            "PreCompact": [
            {
                "hooks": [
                    {
                        "type": "command",
                        "command": (
                            "printf 'Keep: latest user ask, active "
                            ".towel/.current task, modified files, verified "
                            "check/lint results, and next step. Omit completed "
                            "tangents and facts already in .towel/notes.md.\\n'"
                        ),
                    }
                ],
            }
        ],
        "SessionStart": [
                {
                    "type": "command",
                    "command": "python3 ./hooks/notes_session.py",
                    "timeout": 15,
                }
            ],
            "PreToolUse": [
                {
                    "matcher": "run_command",
                    "hooks": [
                        {
                            "type": "command",
                            "command": "python3 ./hooks/git_guard.py",
                            "timeout": 15,
                        }
                    ],
                },
                {
                    "matcher": "invoke_subagent",
                    "hooks": [
                        {
                            "type": "command",
                            "command": "python3 ./hooks/agy_model_hook.py",
                            "timeout": 15,
                        }
                    ],
                },
            ],
            "PreInvocation": [
                {
                    "type": "command",
                    "command": "python3 ./hooks/agy_context_watch.py",
                    "timeout": 5,
                }
            ],
            "Stop": [
                {
                    "type": "command",
                    "command": "python3 ./hooks/towel_repo_clean.py",
                    "timeout": 15,
                }
            ],
        }
    }
    return json.dumps(hooks, indent=2) + "\n"


def render_agy_reviewer_hooks_json() -> str:
    """Per-agent hook file at `.agents/hooks/reviewer-hooks.json`."""
    hooks = {
        "towel-reviewer": {
            "PreToolUse": [
                {
                    "matcher": "run_command",
                    "hooks": [
                        {
                            "type": "command",
                            "command": "python3 ./reviewer_guard.py",
                            "timeout": 15,
                        }
                    ],
                }
            ]
        }
    }
    return json.dumps(hooks, indent=2) + "\n"


def render_agy_worker_hooks_json() -> str:
    """Per-agent hook file at `.agents/hooks/worker-hooks.json`."""
    hooks = {
        "towel-worker": {
            "PreToolUse": [
                {
                    "matcher": "invoke_subagent",
                    "hooks": [
                        {
                            "type": "command",
                            "command": "python3 ./reviewer_guard.py",
                            "timeout": 15,
                        }
                    ],
                }
            ]
        }
    }
    return json.dumps(hooks, indent=2) + "\n"


def render_settings_json() -> str:
    """Claude Code `.claude/settings.json`."""
    allow = render.sectioned_list("config/permissions.txt",
                                  sections=("shared",), tools_dir=TOOLS_DIR)
    hooks = {
        "PreToolUse": [
            {
                "matcher": "Bash",
                "hooks": [
                    {
                        "type": "command",
                        "command": 'python3 "$CLAUDE_PROJECT_DIR/'
                                   '.claude/hooks/git_guard.py"',
                    }
                ],
            }
        ],
        "Stop": [
            {
                "hooks": [
                    {
                        "type": "command",
                        "command": 'python3 "$CLAUDE_PROJECT_DIR/'
                                   '.claude/hooks/towel_repo_clean.py"',
                    }
                ],
            }
        ],
        "PreCompact": [
            {
                "hooks": [
                    {
                        "type": "command",
                        "command": (
                            "printf 'Keep: latest user ask, active "
                            ".towel/.current task, modified files, verified "
                            "check/lint results, and next step. Omit completed "
                            "tangents and facts already in .towel/notes.md.\\n'"
                        ),
                    }
                ],
            }
        ],
        "SessionStart": [
            {
                "matcher": "startup|resume|clear|compact",
                "hooks": [
                    {
                        "type": "command",
                        "command": 'python3 "$CLAUDE_PROJECT_DIR/'
                                   '.claude/hooks/notes_session.py"',
                        "timeout": 15,
                    }
                ],
            }
        ],
    }
    return json.dumps({
        "autoMemoryEnabled": False,
        "env": {"CLAUDE_AUTOCOMPACT_PCT_OVERRIDE": CLAUDE_AUTOCOMPACT_PCT},
        "permissions": {"allow": allow},
        "hooks": hooks,
    }, indent=2) + "\n"


def render_opencode_config() -> str:
    """OpenCode V2 `.opencode/opencode.json` (no compaction override)."""
    rules = []
    for entry in render.sectioned_list("config/permissions.txt",
                                       sections=("shared",),
                                       tools_dir=TOOLS_DIR):
        command = entry[len("Bash("):-len(":*)")]
        rules.append({"action": "shell", "resource": f"{command} *",
                      "effect": "allow"})
    return json.dumps({
        "permissions": rules,
        "instructions": [NOTES_INSTRUCTION],
        "compaction": dict(OPENCODE_COMPACTION),
        "experimental": {"subagent_depth": OPENCODE_SUBAGENT_DEPTH},
    }, indent=2) + "\n"
