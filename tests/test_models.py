#!/usr/bin/env python3
"""Tests for probe-free `towel --models` (free multi-provider model selection).

Run: python3 tests/test_models.py
"""
import subprocess
import sys
import tempfile
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent
TOWEL = REPO / "towel.py"
sys.path.insert(0, str(REPO))
from agentgen.models import current  # noqa: E402

FAILS = []
N = [0]


def check(cond, msg):
    N[0] += 1
    if not cond:
        FAILS.append(msg)


def run_towel(root, *args):
    return subprocess.run(
        [sys.executable, str(TOWEL), *args],
        cwd=root, capture_output=True, text=True,
    )


def main():
    # OpenCode: omits model by default, accepts any provider/model, preserves on re-init.
    oc = Path(tempfile.mkdtemp())
    subprocess.run(["git", "init", "-q"], cwd=oc, check=True)
    run_towel(oc, "--name", "p", "--desc", "d", "--harness", "opencode", "-y")
    check(current(oc / ".opencode/agents/worker.md") == "",
          "opencode worker inherits by default")
    check(current(oc / ".opencode/agents/reviewer.md") == "",
          "opencode reviewer inherits by default")

    r = run_towel(oc, "--models")
    check(r.returncode == 0 and "(inherits session model)" in r.stdout, r.stdout)

    # Multi-provider mix (Gemini + OpenAI / Claude with variant).
    r = run_towel(oc, "--models", "--worker", "google/gemini-2.5-flash",
                  "--reviewer", "openai/gpt-5.4#high")
    check(r.returncode == 0, r.stderr)
    check(current(oc / ".opencode/agents/worker.md") == "google/gemini-2.5-flash",
          "opencode accepts Gemini model")
    check(current(oc / ".opencode/agents/reviewer.md") == "openai/gpt-5.4#high",
          "opencode accepts OpenAI model with variant")

    # Preserved across forced re-init.
    run_towel(oc, "--name", "p", "--desc", "d", "--harness", "opencode", "-y")
    check(current(oc / ".opencode/agents/worker.md") == "google/gemini-2.5-flash",
          "worker model preserved on re-init")
    check(current(oc / ".opencode/agents/reviewer.md") == "openai/gpt-5.4#high",
          "reviewer model preserved on re-init")

    # Revert to inherit removes model: line on OpenCode.
    run_towel(oc, "--models", "--worker", "inherit", "--reviewer", "clear")
    check(current(oc / ".opencode/agents/worker.md") == "",
          "inherit removes worker model: on opencode")
    check(current(oc / ".opencode/agents/reviewer.md") == "",
          "clear removes reviewer model: on opencode")

    # AGY: stores explicit invoke_subagent models in .towel/towel.json (never agent frontmatter).
    agy = Path(tempfile.mkdtemp())
    subprocess.run(["git", "init", "-q"], cwd=agy, check=True)
    run_towel(agy, "--name", "p", "--desc", "d", "--harness", "agy", "-y")
    from agentgen.models import current_agy_models
    check(current(agy / ".agents/agents/worker.md") == "",
          "agy worker.md omits model:")
    check(current(agy / ".agents/agents/reviewer.md") == "",
          "agy reviewer.md omits model:")
    check(current_agy_models(agy) == {"worker": "Gemini Helium (High)",
                                      "reviewer": "Gemini Neon (High)"},
          f"agy default models: {current_agy_models(agy)}")
    run_towel(agy, "--models", "--worker", "inherit",
              "--reviewer", "Gemini Carbon (High)")
    check(current_agy_models(agy) == {"worker": "inherit",
                                      "reviewer": "Gemini Carbon (High)"},
          f"agy updated models: {current_agy_models(agy)}")
    run_towel(agy, "--name", "p", "--desc", "d", "--harness", "agy", "-y")
    check(current_agy_models(agy) == {"worker": "inherit",
                                      "reviewer": "Gemini Carbon (High)"},
          "agy models preserved on re-init")
    r = run_towel(agy, "--models", "--list")
    check("Gemini Neon (High)" in r.stdout and "Gemini Carbon (High)" in r.stdout,
          r.stdout)

    # Claude: omits by default, accepts aliases, clears cleanly.
    cc = Path(tempfile.mkdtemp())
    subprocess.run(["git", "init", "-q"], cwd=cc, check=True)
    run_towel(cc, "--name", "p", "--desc", "d", "--harness", "claude", "-y")
    check(current(cc / ".claude/agents/worker.md") == "", "claude inherits by default")
    run_towel(cc, "--models", "--worker", "sonnet", "--reviewer", "opus")
    check(current(cc / ".claude/agents/worker.md") == "sonnet", "claude worker sonnet")
    check(current(cc / ".claude/agents/reviewer.md") == "opus", "claude reviewer opus")
    run_towel(cc, "--models", "--worker", "clear")
    check(current(cc / ".claude/agents/worker.md") == "", "claude clear removes model:")

    if FAILS:
        for m in FAILS:
            print(f"FAIL {m}")
        return 1
    print(f"ok: models (probe-free), {N[0]} checks passed")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
