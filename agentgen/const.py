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

# Legacy OpenCode compaction blocks emitted by v15.4-v15.7; removed on
# upgrade while preserving any custom user compaction policy.
OPENCODE_COMPACTION_LEGACY = (
    {"auto": True, "background": False, "keep": {"tokens": 10000}},
    {"auto": False, "background": False, "keep": {"tokens": 0}},
)

AGENTS_IMPORT = "@AGENTS.md"

GEN_BEGIN = ("<!-- BEGIN GENERATED:project-context "
             "(source: /explore, requirements only, max 300 tokens) -->")
GEN_END = "<!-- END GENERATED:project-context -->"

# Two commands across all three harnesses.
SKILLS = ["explore", "review"]
SKILL_EFFORT = {"explore": "medium", "review": "high"}
ARG_HINTS = {"explore": "[focus]", "review": "[focus]"}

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

# Default models written into fresh agent files (OpenCode/Claude omit `model:`
# so free session-level model switching works out of the box).
DEFAULT_MODELS = {
    "agy": {"worker": "flash", "reviewer": "pro"},
    "opencode": {},
    "claude": {},
}
