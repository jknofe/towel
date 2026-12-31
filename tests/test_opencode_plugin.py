#!/usr/bin/env python3
"""Tests for the slim `.opencode/plugins/towel.js` plugin.

Run: python3 tests/test_opencode_plugin.py
"""
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent
TOWEL = REPO / "towel.py"

FAILS = []
N = [0]


def check(cond, msg):
    N[0] += 1
    if not cond:
        FAILS.append(msg)


def main():
    root = Path(tempfile.mkdtemp())
    subprocess.run(["git", "init", "-q", "-b", "main"], cwd=root, check=True)
    subprocess.run(["git", "-C", str(root), "-c", "user.name=t", "-c", "user.email=t@t",
                    "commit", "-q", "--allow-empty", "-m", "init"], check=True)
    subprocess.run([sys.executable, str(TOWEL), "--name", "p", "--desc", "d",
                    "--harness", "opencode", "-y"],
                   cwd=root, capture_output=True, text=True, check=True)

    plugin = root / ".opencode/plugins/towel.js"
    check(plugin.is_file(), "plugin written to .opencode/plugins/towel.js")
    text = plugin.read_text(encoding="utf-8")
    check('id: "towel"' in text, "plugin id is towel")
    check("git_guard.py" in text and "towel_repo_clean.py" in text,
          "plugin wires git_guard.py and towel_repo_clean.py")
    check("context_watch" not in text and "compaction" not in text,
          "plugin drops compaction and context_watch code")
    check(len(text.splitlines()) < 110, f"plugin stays slim ({len(text.splitlines())} lines)")

    if shutil.which("node"):
        # Verify plugin runs cleanly and enforces ownership, git_guard, and dirty .towel.
        harness_js = root / "test_plugin.mjs"
        harness_js.write_text(f"""
import plugin from {repr(plugin.as_uri())}
import {{ writeFileSync }} from "node:fs"
import {{ join }} from "node:path"

const root = {repr(str(root))}
const hooks = {{}}
const synth = []
const sessions = {{
  root: {{ id: "root", location: {{ directory: root }} }},
  other: {{ id: "other", location: {{ directory: "/tmp" }} }},
  child: {{ id: "child", parentID: "root", location: {{ directory: root }} }},
}}
const ctx = {{
  location: {{ directory: root }},
  tool: {{ hook: async (name, fn) => {{ hooks[name] = fn }} }},
  session: {{
    hook: async (name, fn) => {{ hooks[name] = fn }},
    get: async ({{ sessionID }}) => sessions[sessionID],
    list: async () => ({{ data: [] }}),
    synthetic: async (msg) => {{ synth.push(msg) }},
  }},
}}
await plugin.setup(ctx)

// git_guard blocks merge on main, allows git status.
let blocked = false
try {{ hooks["execute.before"]({{ tool: "shell", input: {{ command: "git merge topic" }} }}) }}
catch {{ blocked = true }}
if (!blocked) throw new Error("git merge not blocked")
hooks["execute.before"]({{ tool: "shell", input: {{ command: "git status" }} }})

// dirty .towel fires once on root session, never on other project or child.
writeFileSync(join(root, ".towel/notes.md"), "# Notes\\n- dirty\\n")
await hooks["experimental.idle"]({{ sessionID: "other", background: [] }})
if (synth.length !== 0) throw new Error("foreign session triggered idle hook")
await hooks["experimental.idle"]({{ sessionID: "child", background: [] }})
if (synth.length !== 0) throw new Error("child session triggered idle hook")
await hooks["experimental.idle"]({{ sessionID: "root", background: [] }})
if (synth.length !== 1) throw new Error("root dirty .towel did not trigger")
await hooks["experimental.idle"]({{ sessionID: "root", background: [] }})
if (synth.length !== 1) throw new Error("second idle pass did not let turn stop")
console.log("PLUGIN_OK")
""", encoding="utf-8")
        r = subprocess.run(["node", str(harness_js)], capture_output=True, text=True)
        check(r.returncode == 0 and "PLUGIN_OK" in r.stdout,
              f"node plugin run failed: rc={r.returncode} out={r.stdout!r} err={r.stderr!r}")

    if FAILS:
        for m in FAILS:
            print(f"FAIL {m}")
        return 1
    print(f"ok: opencode plugin, {N[0]} checks passed")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
