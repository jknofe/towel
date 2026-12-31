"""Shared constants: paths, markers, harness roster, and role configuration."""

from datetime import date

TODAY = date.today().isoformat()

FRAMEWORK_VERSION = "20.0"

TOWEL_DIR = ".towel"
LEGACY_AI_DIR = ".ai"
TOWEL_JSON = ".towel/towel.json"
LEGACY_FRAMEWORK_JSON = ".ai/agent/framework.json"
TOOLS_DIR = ".towel/tools"

NOTES_INSTRUCTION = ".towel/notes.md"
LEGACY_NOTES_INSTRUCTION = ".ai/notes.md"

AGY_DIR = ".agents"
OPENCODE_DIR = ".opencode"
OPENCODE_SUBAGENT_DEPTH = 2

# Minimal OpenCode compaction defaults: native auto trigger stays on as safety
# net, short 10k verbatim tail kept beside the summary. Only v15.4/v15.5's
# broken `auto: false` block is replaced on upgrade; custom policies survive.
OPENCODE_COMPACTION = {"auto": True, "background": False,
                       "keep": {"tokens": 10000}}
OPENCODE_COMPACTION_LEGACY = (
    {"auto": False, "background": False, "keep": {"tokens": 0}},
)

# Default Claude Code auto-compact override (~150k-165k on 400k models).
CLAUDE_AUTOCOMPACT_PCT = "40"

AGENTS_IMPORT = "@AGENTS.md"

GEN_BEGIN = ("<!-- BEGIN GENERATED:project-context "
             "(source: /towel-explore, requirements only, max 300 tokens) -->")
GEN_END = "<!-- END GENERATED:project-context -->"

# Four commands across all three harnesses (`towel-` prefix avoids clashing
# with Claude Code's built-in `/review` and any future `/explore`).
SKILLS = ["towel", "towel-explore", "towel-review", "towel-task"]
SKILL_EFFORT = {
    "towel": "low",
    "towel-explore": "medium",
    "towel-review": "high",
    "towel-task": "low",
}
ARG_HINTS = {
    "towel": "[models|upgrade|switch <harness>|notes]",
    "towel-explore": "[focus]",
    "towel-review": "[focus]",
    "towel-task": "[list|tree|add <id> <idea>|archive <id>]",
}

# Supported harnesses in v20.0 (copilot dropped).
HARNESSES = ["agy", "opencode", "claude"]

ASK_TOOL = {
    "agy": "ask_question",
    "opencode": "question",
    "claude": "AskUserQuestion",
}

HARNESS_BACKUP_DIR = ".towel/.harness-backup"
UPGRADE_BACKUP_DIR = ".towel/.upgrade-backup"

# Directories/files owned by each harness as command entry points.
HARNESS_ENTRY_PATHS = {
    "agy": [f"{AGY_DIR}/skills", f"{AGY_DIR}/agents",
            f"{AGY_DIR}/hooks", f"{AGY_DIR}/hooks.json"],
    "opencode": [f"{OPENCODE_DIR}/commands", f"{OPENCODE_DIR}/agents",
                 f"{OPENCODE_DIR}/plugins", f"{OPENCODE_DIR}/hooks",
                 f"{OPENCODE_DIR}/opencode.json"],
    "claude": [".claude", "CLAUDE.md"],
}

ROLES = ("worker", "reviewer")
ROLE_TURNS = {"worker": 100, "reviewer": 50}

# Read-only shell commands allowed inside reviewer; synced with
# templates/hooks/reviewer_guard.py (tests/test_reviewer_guard.py checks equality).
REVIEWER_SHELL = [
    "git diff", "git show", "git log", "git status", "grep",
    "rg", "cat", "ls", "head", "tail", "wc", "gh pr view",
    "gh pr diff", "gh pr checks", "gh run view",
]

AGENT_FILES = {
    "agy": {
        "worker": f"{AGY_DIR}/agents/worker.md",
        "reviewer": f"{AGY_DIR}/agents/reviewer.md",
    },
    "opencode": {
        "worker": f"{OPENCODE_DIR}/agents/worker.md",
        "reviewer": f"{OPENCODE_DIR}/agents/reviewer.md",
    },
    "claude": {
        "worker": ".claude/agents/worker.md",
        "reviewer": ".claude/agents/reviewer.md",
    },
}

# Default models:
# - AGY stores explicit `invoke_subagent` Model values in `.towel/towel.json`
#   (enforced by `.agents/hooks/agy_model_hook.py`) because `.agents/agents/*.md`
#   frontmatter only accepts coarse tiers (`pro` resolves to Helium in AGY 1.6.7).
# - OpenCode/Claude omit `model:` so free session-level switching works out of the box.
DEFAULT_MODELS = {
    "agy": {
        "worker": "Gemini Helium (High)",
        "reviewer": "Gemini Neon (High)",
    },
    "opencode": {},
    "claude": {},
}

AGY_SUBAGENT_MODELS = [
    "Gemini Neon (High)",
    "Gemini Neon (XHigh)",
    "Gemini Neon (Medium)",
    "Gemini Neon (Low)",
    "Gemini Carbon (High)",
    "Gemini Carbon (Medium)",
    "Gemini Carbon (Low)",
    "Gemini Helium (High)",
    "Gemini Helium (XHigh)",
    "Gemini Helium (Medium)",
    "Gemini Helium (Low)",
    "Gemini Hydrogen (High)",
    "Orchestrator (Neon)",
    "Orchestrator (Carbon)",
    "pro",
    "flash",
    "flash_lite",
    "inherit",
]
