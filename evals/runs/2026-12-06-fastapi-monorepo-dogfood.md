## Dogfood: audit → harden → guards → rules on a production FastAPI + Postgres monorepo (2026-12-05/06)

Same repo as `2026-11-11-fastapi-monorepo.md`: a shared core plus several apps, ~1,500 collected tests
(testcontainers Postgres, per-test rollback, 13 inherited `Base…Tests` suites). goalpost 0.1.1, three
agent sessions, each with a report and a friction log. The fixes from those logs are goalpost 0.2.0.

### Score: 12 → 18/20 (16 on a strict reading; the agent scored its own work)

| # | Area | Before | After | What moved it |
|---|---|---|---|---|
| 2 | Loop speed | 1 | 2 | `-n0` on single-file and affected-only targets: one file 18.7 → ~10.5 s warm, affected-only 16–22 → 9–12 s. Two xdist workers each starting a Postgres container cost more than they save at that size |
| 3 | Real dependencies | 1 | 2 | Migration drift test (pytest-alembic, as an inherited suite in core). 105 migrations, no real drift. It bites: a probe column fails with `op.add_column(…)` |
| 8 | Agent guidance | 1 | 2 | Rules refreshed: fix the code not the test, value gate, done = command + output, enforcement tags (95 → 111 lines) |
| 9 | Enforcement | 0 | 2 | Kit installed: Stop hook (affected backend tests + frontend typecheck), test lock, edit watch, CI integrity |
| 10 | Guards | 1 | 2 | Harness guards (no process exits / report hooks, every skip has a reason): 0 offenders, both bite on a probe |

Unchanged: commands 2, boundaries 2, assertions 2, determinism 1, hygiene 1.

### What the runs found in goalpost itself

- **A blind spot that looked like enforcement.** testmon tracks only files under its rootdir. The app's
  run also collects the shared core's tests, so a core-only change selected 0 tests and the Stop hook
  was green without running anything. → 0.2.0: the audit warns about it; `harden` requires proving
  that every watched glob selects tests.
- **A lock bypass.** `make test-file x; sed -i … test_x.py` was allowed, because a command that runs
  tests was exempt as a whole. → 0.2.0 judges each command of a chain.
- **The rubric didn't reproduce.** On the unchanged repo, a blind re-audit moved 5 of 10 areas by ±1
  against the November audit. → 0.2.0: anchors for 0/1/2 per area, warm-run timing rules.
- **The Stop hook blamed the change for a flake and for a timeout.** It caught a pre-existing
  time-window flake (DB `now()` vs host clock) and, on a starved machine, a 360 s timeout, both with
  "fix the code, not the test". → 0.2.0: distinct timeout message, optional `retry`, advice per check kind.
- **Drift test pitfalls:** async `env.py` gets the AsyncEngine itself, migrations need their own empty
  database, and tables that tests map onto the shared `Base` make the check pass alone but fail in the
  full suite. → 0.2.0 ships the recipe as `templates/guards/python/migrations/`.
- Fact-sheet gaps the auditor filled by hand (inherited suites per app, unmarked tests, `monkeypatch`
  mocks, whole-module skips, a coverage false positive from a commented line) → all in `audit.py` 0.2.0.
