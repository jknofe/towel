// OpenCode V2 plugin for towel: git guardrails and clean .towel repo check.
import { spawnSync } from "node:child_process"
import { existsSync, realpathSync } from "node:fs"
import { join, resolve } from "node:path"

const HOOKS = ".opencode/hooks"
const MAX_OWNERS = 1024

function run(directory, script, payload) {
  return spawnSync("python3", [join(directory, HOOKS, script)], {
    cwd: directory,
    input: JSON.stringify(payload),
    encoding: "utf8",
    timeout: 15000,
  })
}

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
  } catch {
    return true
  }
}

export default {
  id: "towel",
  setup: async (ctx) => {
    const directory = [ctx.location.directory, ctx.location.project?.directory]
      .find((dir) => dir && existsSync(join(dir, HOOKS)))
    if (!directory) return

    const real = (dir) => {
      try { return realpathSync(dir) } catch { return resolve(dir) }
    }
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
      } catch {
        return false
      }
    }

    const told = new Set()

    await ctx.tool.hook("execute.before", (call) => {
      const result = run(directory, "git_guard.py", {
        tool_name: call.tool, tool_input: call.input, cwd: directory,
      })
      if (result.status === 2) throw new Error(result.stderr.trim() || "Blocked by git_guard.py")
    })

    await ctx.session.hook("experimental.idle", async ({ sessionID, background }) => {
      if (!(await own(sessionID))) return
      let session
      try {
        session = await ctx.session.get({ sessionID })
      } catch {
        return
      }
      if (session.parentID) return
      if (background.length > 0 || await descendantBusy(ctx, sessionID)) return
      const result = run(directory, "towel_repo_clean.py", {
        cwd: directory, stop_hook_active: told.delete(sessionID),
      })
      let verdict = {}
      try {
        verdict = JSON.parse(result.stdout)
      } catch {
        return
      }
      if (verdict.decision !== "block") return
      told.add(sessionID)
      await ctx.session.synthetic({
        sessionID, text: verdict.reason, description: "Uncommitted .towel changes",
      })
    })
  },
}
