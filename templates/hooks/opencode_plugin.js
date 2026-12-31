// OpenCode V2 plugin for towel: git guardrails, clean .towel check,
// 100k delegation cue, and 150k safe-idle auto-compaction with recovery entry.
import { spawnSync } from "node:child_process"
import { existsSync, realpathSync } from "node:fs"
import { join, resolve } from "node:path"

const HOOKS = ".opencode/hooks"
const MAX_OWNERS = 1024
const WARN_AT = 100000
const COMPACT_AT = 150000
const WARN_KEY = "towel-context"
const RECOVERY_KEY = "towel-recovery"
const WARN_TEXT = "Context is >=100k tokens: delegate any edit-test-fix loop or multi-file read/edit to worker so main stays lean."
const recoveryLine = (id) => "- Full history (read-only): `opencode session export " + id + "`"

const run = (dir, script, payload) => spawnSync("python3", [join(dir, HOOKS, script)], {
  cwd: dir, input: JSON.stringify(payload), encoding: "utf8", timeout: 15000,
})

async function descendantBusy(ctx, rootID) {
  try {
    const pending = new Set([rootID])
    for (const parentID of pending) {
      let cursor
      do {
        const page = await ctx.session.list(cursor ? { cursor } : { parentID, limit: 50 })
        for (const child of page.data) {
          if ((child.time?.busy ?? 0) > (child.time?.idle ?? 0)) return true
          pending.add(child.id)
        }
        cursor = page.cursor?.next
      } while (cursor)
    }
    return false
  } catch { return true }
}

export default {
  id: "towel",
  setup: async (ctx) => {
    const directory = [ctx.location.directory, ctx.location.project?.directory]
      .find((dir) => dir && existsSync(join(dir, HOOKS)))
    if (!directory) return

    const real = (dir) => { try { return realpathSync(dir) } catch { return resolve(dir) } }
    const mine = new Set([ctx.location.directory, directory].filter(Boolean).map(real))
    const owners = new Map()
    const own = async (sessionID) => {
      if (owners.has(sessionID)) return owners.get(sessionID)
      try {
        const dir = (await ctx.session.get({ sessionID }))?.location?.directory
        if (typeof dir !== "string" || !dir) return false
        if (owners.size >= MAX_OWNERS) owners.clear()
        const answer = mine.has(real(dir))
        owners.set(sessionID, answer)
        return answer
      } catch { return false }
    }

    const told = new Set()
    const warned = new Set()
    const compacted = new Map()

    await ctx.session.hook("compaction", async (event) => {
      if (!(await own(event.sessionID))) return
      const line = recoveryLine(event.sessionID)
      const entry = ctx.session.instructions?.entry
      event.system.push({
        type: "text",
        text: [
          "Write a lean handoff for the latest user ask only.",
          "Keep: current ask, active .towel/.current task (if relevant), modified files, verified check/lint results, and next move.",
          "Omit completed tangents and facts already in .towel/notes.md.",
          line,
        ].join("\n"),
      })
      // Persist recovery pointer and drop stale >=100k cue outside the summary.
      try { await entry?.put?.({ sessionID: event.sessionID, key: RECOVERY_KEY, value: line }) } catch {}
      try {
        if (typeof entry?.remove === "function") await entry.remove({ sessionID: event.sessionID, key: WARN_KEY })
        warned.delete(event.sessionID)
      } catch {}
    })

    await ctx.tool.hook("execute.before", (call) => {
      const result = run(directory, "git_guard.py", {
        tool_name: call.tool, tool_input: call.input, cwd: directory,
      })
      if (result.status === 2) throw new Error(result.stderr.trim() || "Blocked by git_guard.py")
    })

    await ctx.session.hook("experimental.idle", async ({ sessionID, background }) => {
      if (!(await own(sessionID))) return
      let session
      try { session = await ctx.session.get({ sessionID }) } catch { return }
      if (session.parentID || background.length > 0 || await descendantBusy(ctx, sessionID)) return

      const result = run(directory, "towel_repo_clean.py", {
        cwd: directory, stop_hook_active: told.delete(sessionID),
      })
      let verdict = {}
      try { verdict = JSON.parse(result.stdout) } catch { return }
      if (verdict.decision === "block") {
        told.add(sessionID)
        await ctx.session.synthetic({ sessionID, text: verdict.reason, description: "Uncommitted .towel changes" })
        return
      }

      if (typeof ctx.session.context !== "function") return
      try {
        const messages = await ctx.session.context({ sessionID })
        const last = messages.findLast((m) => m.type === "assistant" && m.tokens)
        if (!last?.id) return
        const t = last.tokens ?? {}
        const tokens = (t.input ?? 0) + (t.cache?.read ?? 0) + (t.cache?.write ?? 0)
        const entry = ctx.session.instructions?.entry
        if (tokens >= WARN_AT && tokens < COMPACT_AT && !warned.has(sessionID) && typeof entry?.put === "function") {
          await entry.put({ sessionID, key: WARN_KEY, value: WARN_TEXT })
          warned.add(sessionID)
        } else if (tokens < WARN_AT && warned.has(sessionID) && typeof entry?.remove === "function") {
          await entry.remove({ sessionID, key: WARN_KEY })
          warned.delete(sessionID)
        }
        if (tokens < COMPACT_AT || typeof ctx.session.compact !== "function") return
        if (compacted.get(sessionID) === last.id) return
        const idx = messages.indexOf(last)
        if (messages.slice(idx + 1).some((m) => m.type === "compaction")) return
        if (compacted.size >= MAX_OWNERS) compacted.clear()
        compacted.set(sessionID, last.id)
        await ctx.session.compact({ sessionID })
      } catch { return }
    })
  },
}
