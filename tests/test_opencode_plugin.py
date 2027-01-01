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
const entries = new Map()
const opCounts = {{ put: 0, remove: 0 }}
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
    instructions: {{
      entry: {{
        put: async ({{ sessionID, key, value }}) => {{ opCounts.put++; entries.set(sessionID + ":" + key, value) }},
        remove: async ({{ sessionID, key }}) => {{ opCounts.remove++; entries.delete(sessionID + ":" + key) }},
      }},
    }},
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
if (entries.has("other:towel-recovery"))
  throw new Error("foreign session got towel-recovery entry")
if (!entries.get("root:towel-recovery")?.includes("opencode session export root"))
  throw new Error("root compaction missing deterministic towel-recovery entry")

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

// 100k-149k puts towel-context once (root only), clears on <100k, re-adds on re-cross, clears on compaction.
messages = [{{ id: "m_warn", type: "assistant", tokens: {{ input: 120000 }} }}]
const putBefore = opCounts.put
await hooks["experimental.idle"]({{ sessionID: "other", background: [] }})
await hooks["experimental.idle"]({{ sessionID: "child", background: [] }})
if (opCounts.put !== putBefore || entries.has("other:towel-context") || entries.has("child:towel-context"))
  throw new Error("foreign or child session got towel-context hint at 120k")
await hooks["experimental.idle"]({{ sessionID: "root", background: [] }})
if (compacted.length !== 1)
  throw new Error("120k idle must not compact")
if (!entries.get("root:towel-context")?.includes(">=100k") || opCounts.put !== putBefore + 1)
  throw new Error("120k idle missing towel-context hint")
await hooks["experimental.idle"]({{ sessionID: "root", background: [] }})
if (opCounts.put !== putBefore + 1)
  throw new Error("repeated 120k idle called put twice")
messages = [{{ id: "m2", type: "assistant", tokens: {{ input: 50000 }} }}]
await hooks["experimental.idle"]({{ sessionID: "root", background: [] }})
if (compacted.length !== 1)
  throw new Error("below 150k compacted")
if (entries.has("root:towel-context"))
  throw new Error("below 100k did not remove towel-context hint")
// Re-cross 120k, then compact: compaction must clear stale towel-context.
messages = [{{ id: "m_warn2", type: "assistant", tokens: {{ input: 125000 }} }}]
await hooks["experimental.idle"]({{ sessionID: "root", background: [] }})
if (!entries.get("root:towel-context")?.includes(">=100k"))
  throw new Error("re-crossing 120k did not re-add towel-context hint")
await hooks["compaction"]({{ sessionID: "root", system: [] }})
if (entries.has("root:towel-context"))
  throw new Error("compaction did not clear stale towel-context hint")
// Transient put failure must not mark session as warned.
const savedEntry = ctx.session.instructions.entry
ctx.session.instructions.entry = {{
  put: async () => {{ throw new Error("boom") }},
  remove: async () => {{ throw new Error("boom") }},
}}
await hooks["experimental.idle"]({{ sessionID: "root", background: [] }})
ctx.session.instructions.entry = savedEntry
await hooks["experimental.idle"]({{ sessionID: "root", background: [] }})
if (!entries.get("root:towel-context")?.includes(">=100k"))
  throw new Error("failed put blocked retry of towel-context hint")
// Missing instructions API falls back cleanly without throwing.
const noEntryHooks = {{}}
const noEntryComp = []
await plugin.setup({{
  location: {{ directory: root }},
  tool: {{ hook: async (n, fn) => {{ noEntryHooks[n] = fn }} }},
  session: {{
    hook: async (n, fn) => {{ noEntryHooks[n] = fn }},
    get: async ({{ sessionID }}) => sessions[sessionID],
    list: async () => ({{ data: [] }}),
    synthetic: async () => {{}},
    context: async () => [{{ id: "m_big", type: "assistant", tokens: {{ input: 160000 }} }}],
    compact: async ({{ sessionID }}) => {{ noEntryComp.push(sessionID) }},
  }},
}})
await noEntryHooks["compaction"]({{ sessionID: "root", system: [] }})
await noEntryHooks["experimental.idle"]({{ sessionID: "root", background: [] }})
if (noEntryComp.length !== 1)
  throw new Error("missing instructions API blocked compaction")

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
