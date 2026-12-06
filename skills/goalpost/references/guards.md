# Guards

Guard tests check the whole repo's structure instead of one behaviour: they read a runtime
registry (route table, worker job list, ORM metadata) or the AST, never grep text. They run in the
normal suite, need no DB, and finish in seconds. Each one adopts with a **baseline** of existing
offenders that can only shrink, so you can add a rule to a messy repo today.

## Building blocks

- `templates/guards/python/ratchet.py` — `enforce_baseline(name, offenders)`. New offender → fail.
  Listed offender gone → fail until the line is deleted. `UPDATE_BASELINES=1` rewrites on purpose.
- `templates/guards/python/test_guard_harness.py` — two guards every Python repo can take as is:
  no process exits / report hooks in tests (agents have used `sys.exit(0)` to fake green), and every
  skip/xfail carries a reason.

- `templates/guards/python/migrations/` — the model ↔ migration drift check for SQLAlchemy + Alembic
  (recipe below).

Put them in one folder (`tests/guards/` or the repo's equivalent), with `baselines/` beside them.
Adopt: copy, set `REPO` and `TESTS_ROOTS` (every directory whose tests the run collects or inherits,
including the package with inherited `Base…Tests`), run once with `UPDATE_BASELINES=1`, review the
baseline, commit it. Zero offenders → no baseline file to commit; a missing file means "no exceptions".
Check each guard bites: add a probe file that breaks the rule, watch the guard fail, delete the probe.

## Catalog

| Guard | Python | TypeScript | Reads |
|---|---|---|---|
| Test harness (exits, report hooks, skip reasons) | template ready | `.only`/`.skip` without reason via AST or eslint `no-only-tests`, `vitest --allowOnly=false` | AST |
| Import boundaries | import-linter contracts; set `unmatched_ignore_imports_alerting = error` so exceptions only shrink | dependency-cruiser rules | import graph |
| Auth on every non-public route | iterate `app.routes`, require the auth dependency unless on an allow-list | glob `app/**/route.ts`, require the auth helper call (AST via ts-morph) | route table |
| One route per method+path | `app.routes` | Next file routes are unique by construction | route table |
| Job registry ↔ enqueue calls | AST over `enqueue_job("name", …)` vs the worker's registered functions and their parameters | BullMQ `queue.add("name")` vs worker processors | AST + registry |
| Bot handlers registered | every router module is included in the dispatcher | — | registry |
| Request-session scope | each route reaches the DB session dependency at one scope | — | dependency graph |
| Settings ↔ `.env.example` | every settings field has an example entry, and no stale keys | `env.ts` (t3-env / zod schema) ↔ `.env.example` | settings model |
| Migrations ↔ models | `templates/guards/python/migrations/` (pytest-alembic: model ↔ DDL, single head) | `drizzle-kit check` + `drizzle-kit generate` produces no diff in CI | migrations |
| Strict test config stays on | meta-test reads pytest config: `--strict-markers`, `xfail_strict` | meta-test reads vitest config: `allowOnly: false` | config |
| Suite cost | fail tests over a time budget unless `@pytest.mark.slow(reason=…)` (pydantic-ai cost guards) | `testTimeout` per project | runtime |

When the repo already has guards (e.g. a job-registry or session-scope test), keep them, give them
baselines if they lack one, and list them in the rules file with `[guard: <test name>]`.

## Migration drift (SQLAlchemy + Alembic)

The suite builds its schema with `create_all`, so a model change shipped without a migration passes
CI and breaks `alembic upgrade head` on deploy. The template upgrades an **empty** database to head
and autogenerates against the models; any diff is a missing migration.

1. Dev dependency `pytest-alembic` in **every** project whose tests run it. In a uv workspace an
   app's `uv sync --dev` (what CI runs) installs only that app's group: check with
   `uv sync --dev --dry-run` in each project.
2. Copy `fixtures.py` (an empty database per test in the session's Postgres container, and the
   `skip_test_models` filter) and `test_migrations.py`; adjust the `Base` import, the container
   fixture name and the path to `alembic.ini`. In a monorepo the test class becomes a shared
   `BaseMigrationTests` that each app subclasses.
3. Patch the app's `migrations/env.py` as in `env_snippet.py`: run on
   `config.attributes["connection"]` when it's set (for async apps it's the AsyncEngine itself), pass
   `include_object`, skip `fileConfig`. The production path stays as it was.
4. Run the drift test alone **and once inside the full suite**: tables that tests map onto the
   shared `Base` only appear when those tests are collected, and that's where a missing
   `include_object` filter shows up.
5. Prove it bites: add a probe column to a model, expect a failure naming `op.add_column(…)`, revert.
   If it finds real drift, don't "fix" models or migrations to get green: report the diff.

## Writing a new guard

1. State the invariant in one sentence, plus what breaks in production if it fails.
2. Get the data from the runtime registry if one exists (imports the app, no DB); otherwise from the AST.
3. Offenders are stable strings (`path::name`, `METHOD /path`, `job_name`), not line numbers.
4. `enforce_baseline("<guard-name>", offenders, "<how to fix>")`; the failure message must tell an
   agent exactly what to change.
5. Add one line to the rules file: the invariant and `[guard: <test name>]`.
