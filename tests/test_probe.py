#!/usr/bin/env python3
"""Tests for `.towel/tools/probe.py`.

Run: python3 tests/test_probe.py
"""
import json
import subprocess
import sys
import tempfile
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO))
from agentgen import content  # noqa: E402

FAILS = []
N = [0]


def check(cond, msg):
    N[0] += 1
    if not cond:
        FAILS.append(msg)


def main():
    with tempfile.TemporaryDirectory() as td:
        parent = Path(td)
        # Decoy manifest above the host repo must never be probed.
        (parent / "package.json").write_text(
            json.dumps({"scripts": {"decoy": "echo nope"}}), encoding="utf-8"
        )

        root = parent / "repo"
        root.mkdir()
        subprocess.run(["git", "init", "-q"], cwd=root, check=True)
        (root / "pyproject.toml").write_text("[project]\nname = 'demo'\n", encoding="utf-8")
        subprocess.run(["git", "add", "pyproject.toml"], cwd=root, check=True)

        probe = root / ".towel/tools/probe.py"
        probe.parent.mkdir(parents=True)
        probe.write_text(content.render_tool_probe(), encoding="utf-8")

        r = subprocess.run(
            [sys.executable, str(probe)],
            cwd=str(parent),
            capture_output=True,
            text=True,
            check=False,
        )
        check(r.returncode == 0, f"probe exited {r.returncode}: {r.stderr}")
        check("pyproject.toml" in r.stdout, f"missing pyproject.toml in:\n{r.stdout}")
        check("package.json" not in r.stdout, f"probed parent package.json:\n{r.stdout}")
        check("decoy" not in r.stdout, f"probed parent script decoy:\n{r.stdout}")
        check("Tracked files: 1" in r.stdout, f"expected 1 tracked file:\n{r.stdout}")

    if FAILS:
        print(f"FAIL ({len(FAILS)})")
        for f in FAILS:
            print("  " + f)
        return 1
    print(f"ok: probe.py, {N[0]} checks passed")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
