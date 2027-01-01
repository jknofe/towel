<h1 align="center">
  <img src="docs/towel-banner.svg" alt="towel" width="720">
</h1>

<p align="center">
  <strong>Gives you local long-term memory, fresh context code reviews, cheap worker subagents, git guardrails and a lightweight task to-do list.
  </strong>
  <br><br>
  <sub><i>"A towel is about the most massively useful thing an interstellar hitchhiker can have." (Douglas Adams)</i></sub>
  <br><br>
</p>

| harness | harness + `towel` |
| --- | --- |
| Agent forgets your repo's quirks on every new session | Local `.towel/notes.md` acts as a long term memory entry point |
| A "review" is just a diff approved by the agent | Review runs inside a fresh context and all `BLOCKING:` bugs are fixed |
| One prompt for a change, web search, or test blows up your main session context | Subagent `worker` takes heavy tasks and edit-test-fix loops on a cheaper model in a fresh session |
| Rules get ignored once context gets long | Hooks block pushes/merges on the default branch, `Co-Authored-By`, and dirty `.towel/` in code |

## Quick start

```bash
git clone https://github.com/jknofe/towel.git && ./towel/install.sh
```

Open a new shell (or `source ~/.zshrc` / `~/.bashrc`), then in any project:

```bash
cd your-project
towel
# or
towel --harness agy -y
```

Inside your agent, run `/towel-explore` once so it learns about your project, the sources, and everything.



### Slash commands

| Command | What it does |
| --- | --- |
| `/towel-explore` | Scans the repo, asks for unwritten rules, writes `AGENTS.md` and `.towel/notes.md` |
| `/towel-review` | Runs a fresh read-only `reviewer` on your diff until `VERDICT: PASS` |
| `/towel-task` | Local TODOs under `.towel/tasks/` (`list`, `tree`, `add <id> <idea>`, `archive`); run with `do <id>` |
| `/towel` | Cheat sheet for models, upgrades, harness switches, and note checks |

### Configure models

OpenCode and Claude Code inherit your session model by default. AGY defaults to `Gemini Helium (High)` for `worker` and `Gemini Neon (High)` for `reviewer` (run `towel --models --reviewer inherit` if your plan has no Neon).

```bash
towel --models
towel --models --worker sonnet --reviewer opus
towel --models --worker inherit --reviewer inherit
```

### Upgrade, switch, uninstall

- Upgrade (also migrates legacy v15.7 `.ai/` repos): `towel -y`
- Switch harness (`agy` / `opencode` / `claude`): `towel --harness opencode -y`
- Uninstall: delete the `# >>> towel >>>` block from `~/.zshrc` or `~/.bashrc`

Your `AGENTS.md` project section, `.towel/` git history, model pins, and custom settings stay intact; retired files move to `.towel/.upgrade-backup/` or `.towel/.harness-backup/`.

## License
MIT. See [LICENSE](LICENSE).
