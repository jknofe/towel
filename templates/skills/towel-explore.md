---
description: Ask what the code cannot tell you and record it as requirements in AGENTS.md
---
Ground the agent in this project. The always-loaded output is small on
purpose: only what changes how work is done here. A repository overview does
not make later tasks faster and is not written at all, here or anywhere else.
What pays is what the repository cannot state itself.

1. Run `python3 ${tools_dir}/probe.py` for a starting point: it prints the
   build/test/lint commands it can detect and the documentation the repo
   already has. Detection is a prompt for step 2, not an answer.
2. Ask the user, and treat their answers as authoritative over anything
   detected:
   - the exact commands they run before pushing, verbatim, flags included.
   - tools and versions this project requires or forbids.
   - unwritten rules: what must not be touched, what always breaks,
     ownership, release or migration order.
   - domain terms an outsider would read wrong.
   Keep it short and bounded. If no human is available, record what probe
   detected and note in `.towel/notes.md` that the questions are open.
3. Fill the `GENERATED:project-context` section of `AGENTS.md`, cap ~300
   tokens, with requirements only:
   - build, test, and lint commands, verbatim, one line each (highest
     priority; confirm probe's detection against the real config).
   - tools and versions this project requires or forbids.
   - the user's rules from step 2.
   - if probe reports a README or `docs/` tree, one line pointing at it
     ("architecture: see docs/design.md"). Do not summarize what the
     repository already documents.
   No purpose paragraph, no module map, no glossary.
4. Record the rest of the user's answers in `.towel/notes.md` or its topic
   leaves under `.towel/notes/`: gotchas, runbooks, decisions, domain terms,
   pointers to sibling repos. Replace entries these answers supersede. Keep
   code summaries out of notes. On Claude Code, a gotcha for one directory or
   file pattern goes in a leaf with `paths:` frontmatter of quoted globs
   (`  - "src/api/**"`); run `python3 ${tools_dir}/notes_check.py --link`
   afterward.
5. Check the hub with `python3 ${tools_dir}/notes_check.py` if it changed.
   Commit `.towel` (`git -C .towel add notes.md && git -C .towel commit -m "explore: project context"`, plus any new leaves).
${hook_offer}
Focus: ${arg_focus}
