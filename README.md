<h1 align="center">
  <img src="docs/towel-banner.svg" alt="towel" width="840">
</h1>

**Local and single developer add-on for Antigravity, OpenCode, and Claude Code with the four things every developer wants when using coding agents.**

> "A towel is about the most massively useful thing an interstellar hitchhiker can have." (Douglas Adams)

### long term local session memory

`.towel/notes.md` loads every session and lives in its own gitignored `.towel/.git` repo, so your project notes stick around without showing up in PRs.

### zero context code review

`/towel-review` starts a fresh read-only reviewer that only sees your diff, tests, and notes, and complains until every `BLOCKING:` issue is fixed.

### working subagents

all code changes, investigations and mostly all task run in a separate `worker` on a cheaper model so your main chat stays small and token costs staying low.

### git sanity hooks

a few hooks which blocks pushes or merges on the default branch, no `Co-Authored-By` trailers, and uncommitted `.towel/` notes.

Runs on Python 3.9+ stdlib with no third-party dependencies. If you want shared org-wide configs for a team, look elsewhere.

## Install

```bash
git clone https://github.com/jknofe/towel.git
cd towel
./install.sh
```

Open a new shell (or `source ~/.zshrc` / `~/.bashrc`), then set up any repo:

```bash
cd your-project
towel                         # interactive
towel --harness agy -y        # or opencode, or claude
```

## Usage

### slash commands
- `/towel-explore` scans the working folder for the sources, asks for unwritten rules, and writes `AGENTS.md` and `.towel/notes.md`.
- `/towel-review` runs the read-only `reviewer` on your current diff.
- `/towel-task` manages local TODOs under `.towel/tasks/` (`list`, `tree`, `add <id> <idea>`, `archive <id>`); work one with `do <id>` or `/goal do <id>`.
- `/towel` prints the CLI cheat sheet for models, upgrades, harness switches, and note checks.

### change working models (session, worker, reviewer)

OpenCode and Claude Code inherit your active session model by default. AGY defaults to `Gemini Helium (High)` for `worker` and `Gemini Neon (High)` for `reviewer` (run `towel --models --reviewer inherit` if your plan does not include Neon).

```bash
towel --models
towel --models --worker google/gemini-2.5-flash --reviewer anthropic/claude-opus-4-5
towel --models --worker inherit --reviewer inherit
```

### upgrading and switching harnesses

Run `towel -y` to upgrade (also migrates legacy `.ai/` repos from v15.7) or `towel --harness opencode -y` to switch harnesses. Your `AGENTS.md` project section, `.towel/` history, model pins, and custom settings stay intact; retired files move to `.towel/.upgrade-backup/` or `.towel/.harness-backup/`.

To uninstall the shell function, remove the `# >>> towel >>>` block from `~/.zshrc` or `~/.bashrc`.

## More

- [docs/benchmark/README.md](docs/benchmark/README.md): 10-step OpenCode benchmark vs v15.7 (-32.4% total tokens, -40.9% main Opus cost).
- [CONCEPT.md](CONCEPT.md): design notes and harness details.

## License

MIT. See [LICENSE](LICENSE).
