---
name: goalpost
description: Audit, harden and bootstrap a repository's test setup for agentic development - a scored audit of the harness (real DB isolation, commands, boundaries, assertions, determinism, agent rules, enforcement, guards), a short path-scoped testing rules file generated from the repo's real fixtures and commands, an enforcement kit (Stop hook that runs affected tests, test lock, edit watch, CI test-integrity check), ratchet-baseline guard tests, and per-stack bootstrap recipes (pytest/FastAPI/Postgres, vitest/Next.js/Drizzle). Use when the user asks to audit or review the test setup, "set up tests" for a repo, make tests agent-proof, stop Claude from editing or skipping tests, lock tests for a task, add a stop hook or test-integrity CI, write or refresh testing rules for agents, add guard or architecture tests, or says "аудит тестов", "настрой тесты", "залочь тесты", "тестовый сетап". Not for writing one test for a feature: follow the repo's own testing rules for that.
---

# goalpost

Make a repo's tests a reliable feedback loop and acceptance gate for coding agents: fast to run,
real where it matters, hard to game. Stance and evidence: `references/principles.md` (read it first
in any mode except lock/unlock).

## Modes

| Mode | When | Read | Writes to the repo? |
|---|---|---|---|
| `audit` | "how good is our test setup", before any other mode | `references/audit.md` | No |
| `rules` | create or refresh the agent testing rules | `references/rules-file.md` | `.claude/rules/testing.md` (after showing the diff) |
| `harden` | install enforcement: Stop hook, test lock, edit watch, CI integrity | `references/harden.md` | `.claude/goalpost/`, `.claude/settings.json`, optional workflow (after a dry run) |
| `lock` / `unlock` | "lock the tests for this task" | the lock section of `references/harden.md` | `.claude/goalpost/lock.json` |
| `guards` | add structural guard tests with ratchet baselines | `references/guards.md` | guard tests + baselines |
| `bootstrap` | the repo has no (or a broken) harness | `references/stacks/python.md` or `references/stacks/typescript.md` | harness, config, commands, seed tests |

No mode named → start with `audit`, then offer the top fixes as the next modes.

## Tools

- `python3 -I ${CLAUDE_SKILL_DIR}/scripts/audit.py <repo> [--fixtures] [--scope <paths>] [--json]` — read-only fact sheet.
- `python3 -I ${CLAUDE_SKILL_DIR}/scripts/install.py <repo> --config <json> [--ci [--ci-name <file>]] [--dry-run] | --uninstall` — the kit (re-run without `--config` to update the scripts and keep the config).
- `${CLAUDE_SKILL_DIR}/templates/` — kit sources, CI workflow, guard templates (harness guards, migration drift).

## Rules for running this skill in someone's repo

- **The repo's own instructions win.** Read its `CLAUDE.md` / `AGENTS.md` first: test-load limits
  (nice, worker counts, "never run the full suite"), branch and worktree rules, who owns which code.
- **Read before you write.** Every mode that writes shows the plan (diff, dry run) and waits for a yes.
- **Never commit or push** unless asked. Never change the repo's tests to make the setup look better.
- **Evidence over opinion.** Quote files, counts and timings; time commands instead of guessing.
- **Repo hooks may block raw runner calls** (any Bash command containing `pytest`). Use the repo's
  wrappers, read and edit files with the editor tools, and don't use escape hatches to get around them.
- **Probe files and editor tools don't mix.** If a script toggles a file to time or prove something,
  re-read it before editing it with the Edit tool, and leave `git status` as you found it.
- **Keep it light.** Prefer the repo's existing wrappers and plugins; add a dependency only when a
  top-3 fix needs it, and say why.
- **Finish with proof:** for `harden`, the simulated hook runs from `references/harden.md`; for
  `bootstrap`, a seed test that passes, then fails when you break the line it guards (revert after).
