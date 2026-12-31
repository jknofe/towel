#!/usr/bin/env python3
"""Tests for the slim `.opencode/plugins/towel.js` plugin (guards + 150k idle compact).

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
    check("context_watch" not in text and "compactionLog" not in text,
          "plugin omits context_watch.py and JSONL diagnostics")
    check("COMPACT_AT = 150000" in text and "opencode session export" in text,
          "plugin has 150k compact trigger and recovery line")
    check(len(text.splitlines()) < 150, f"plugin stays slim ({len(text.splitlines())} lines)")

    if shutil.which("node"):
        harness_js = root / "test_plugin.mjs"
        harness_js.write_text(f"""
import plugin from {repr(plugin.as_uri())}
import {{ writeFileSync }} from "node:fs"
import {{ execSync }} from "node:child_process"
import {{ join }} from "node:path"

const root = {repr(str(root))}
const hooks = {{}}
const synth = []
const compacted = []
let messages = []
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
    context: async () => messages,
    compact: async ({{ sessionID }}) => {{ compacted.push(sessionID) }},
  }},
}}
await plugin.setup(ctx)

// git_guard blocks merge on main, allows git status.
let blocked = false
try {{ hooks["execute.before"]({{ tool: "shell", input: {{ command: "git merge topic" }} }}) }}
catch {{ blocked = true }}
if (!blocked) throw new Error("git merge not blocked")
hooks["execute.before"]({{ tool: "shell", input: {{ command: "git status" }} }})

// compaction hook adds recovery line only for owned sessions.
const evOther = {{ sessionID: "other", system: [] }}
await hooks["compaction"](evOther)
if (evOther.system.length !== 0) throw new Error("foreign session got compaction prompt")
const evRoot = {{ sessionID: "root", system: [] }}
await hooks["compaction"](evRoot)
if (evRoot.system.length !== 1 || !evRoot.system[0].text.includes("opencode session export root"))
  throw new Error("root compaction prompt missing recovery line")

// dirty .towel blocks compact and fires synthetic once.
messages = [{{ id: "m1", type: "assistant", tokens: {{ input: 160000 }} }}]
writeFileSync(join(root, ".towel/notes.md"), "# Notes\\n- dirty\\n")
await hooks["experimental.idle"]({{ sessionID: "other", background: [] }})
if (synth.length !== 0) throw new Error("foreign session triggered idle hook")
await hooks["experimental.idle"]({{ sessionID: "child", background: [] }})
if (synth.length !== 0) throw new Error("child session triggered idle hook")
await hooks["experimental.idle"]({{ sessionID: "root", background: [] }})
if (synth.length !== 1 || compacted.length !== 0)
  throw new Error("dirty .towel must prompt commit and skip compact")

// commit .towel cleanly -> 150k idle triggers compact once per message.
execSync('git -C .towel -c user.name=t -c user.email=t@t add notes.md && git -C .towel -c user.name=t -c user.email=t@t commit -q -m clean', {{ cwd: root }})
await hooks["experimental.idle"]({{ sessionID: "root", background: [] }})
if (compacted.length !== 1 || compacted[0] !== "root")
  throw new Error("clean 150k idle did not compact")
await hooks["experimental.idle"]({{ sessionID: "root", background: [] }})
if (compacted.length !== 1)
  throw new Error("same assistant message compacted twice")

// below 150k does not compact.
messages = [{{ id: "m2", type: "assistant", tokens: {{ input: 50000 }} }}]
await hooks["experimental.idle"]({{ sessionID: "root", background: [] }})
if (compacted.length !== 1)
  throw new Error("below 150k compacted")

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
