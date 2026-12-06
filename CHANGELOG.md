# Changelog

## 0.2.0 (2026-12-06)

From dogfooding on a production FastAPI monorepo and a Next.js app ([runs](evals/runs/)).

**Kit**
- Lock: each command of a chain (`;`, `&&`, `||`, `|`) is judged on its own, so a test run no longer
  exempts a write in the same command. Clearing the lock from the agent gets its own message.
- Stop hook: failures show error lines and the runner's summary (ANSI stripped) instead of a blind
  40-line tail; timeouts say "no result" instead of "fix the code"; advice per check `kind`
  (`tests`, `typecheck`, …); optional `retry` for checks with known flakes.
- Integrity: local base from `config.json` `base` (e.g. `dev`); the "moved tests" note only when
  something dropped.
- Installer: `--ci-name`; the dry run prints the merged hook list; edit-watch timeout 30 s; the Stop
  timeout accounts for retries.

**Audit**
- Rubric with 0/1/2 anchors per area and timing rules (warm runs, testmon cold starts, proving
  affected-only runs select tests). A short shape for repos with no tests.
- `audit.py`: test kinds counted per test and unmarked tests; base suites with where each is
  subclassed (repo-wide); own-code mocks across `patch`, `patch.object`, `monkeypatch.setattr` with
  targets; whole-module skips; time-freeze and wall-clock use; migration drift detection; make
  targets with their runner command; warnings for xdist on single-file targets and testmon blind
  spots; `--scope`; commented-out config no longer counts; guard files no longer count as escapes or
  assertion-free; `it.only` / `it.skip` count as tests.

**Guards**
- `templates/guards/python/migrations/`: pytest-alembic drift check with an empty database per test,
  a filter for test-only models, and the `env.py` changes for sync and async apps.
- Harness guards take several test roots, run in one AST pass, and say what to do with zero offenders.

**Recipes and references**
- `stacks/typescript.md` rewritten from a real bootstrap (vitest version vs peer ranges, global `db`
  → per-worker database + TRUNCATE, real better-auth sessions, `provide`/`inject`, `next build`
  type-checking tests, lockfile review). No longer a draft.
- `harden.md`: prove every watched glob selects tests, cold starts, conftest and pyproject trade-offs,
  simulations that actually exercise green and cached runs.
- Rules: `[config]` tag; what to cut when a rich rules file is all true.

**Plugin**
- Tests for the scripts, kit and guard templates (34, pytest) and a CI workflow.

## 0.1.1 (2026-12-05)

The harness half gets equal billing: named test kinds, inherited contract suites, the fast-loop
rule spelled out, README harness section.

## 0.1.0 (2026-12-05)

First public version: audit, rules, harden (Stop hook, test lock, edit watch, CI integrity), guards,
bootstrap recipes.
