## Test setup audit: a production FastAPI + Postgres monorepo (2026-11-11)

Strong harness and real guards, but the narrow loop is 4× slower than it needs to be and nothing enforces the rules.

Scope: `apps/<app>/backend` (636 tests / 98 files) + `core/backend` (447 / 44), branch `dev`.

| # | Area | Score | Evidence |
|---|---|---|---|
| 1 | Commands | 2 | `make test-file` / `test-quick` (testmon) / `test`, documented in `.claude/rules/testing.md` and CLAUDE.md |
| 2 | Loop speed | 0 | `make test-file file=…/payments/test_payment_status.py` = **34 s** wall; a DB-free guard file = 13 s. Cause: `addopts` has `-n 2`, so one file spawns 2 xdist workers, each importing the app (~4.7 s) and starting its own Postgres container. Same file with `-n0`: **7.4 s** |
| 3 | Real dependencies | 1 | testcontainers Postgres + per-test rollback (core `fixtures/database.py`), Redis in-memory. Schema via `create_all`, so migrations are untested beyond `test_migrations_single_head.py` |
| 4 | Boundaries | 1 | Contract tests drive HTTP/bot/worker; own-code `patch()` rare (3 app, 16 core). Marker lines contract 336 / business 198 / regression 40 ≈ 58/34/7 vs the 80/15/5 target; 75/98 files import `app.services`/`app.infrastructure` (mostly for setup) |
| 5 | Assertions | 1 | dirty-equals in 53 places; inline-snapshot installed, 0 uses; 3 tests with no visible assertion (e.g. `test_refund_of_an_unknown_payment_does_not_crash`) |
| 6 | Determinism | 1 | Random ids per test, documented time-window flake; no random order, no `--strict-config` |
| 7 | Hygiene | 1 | 6 skips, all with reasons; no harness escapes; coverage commented out, so dead fixtures go unseen |
| 8 | Agent guidance | 2 | Path-scoped 95-line rules file with a fixture table per folder, "fixtures that don't exist", gotchas. Missing: "fix the code, not the test", value gate, enforcement tags |
| 9 | Enforcement | 0 | Hooks: SessionStart + 3 PreToolUse guards, no Stop hook, no test lock, no CI integrity check |
| 10 | Guards | 2 | import-linter in CI (3 contracts), `test_enqueued_jobs`, `test_session_scope`, `test_worker_registration`, admin route-table guards, migrations single head. No baselines needed yet |

**Total: 11/20**

### Top 3 fixes
1. **Make the one-file loop fast**: `-n0` in `test-file` (and drop `-v --color=yes` for agent runs) → 34 s → ~8 s per file, on every iteration of every session. Mode: none (Makefile one-liner per app). First step: add `-n0` to `apps/*/Makefile` `test-file`.
2. **Enforcement kit**: Stop hook running `make test-quick APP=<app>` when backend `.py` changes (and frontend typecheck when `.vue/.ts` changes), test lock on request, CI integrity on PRs. Mode: `harden`. First step: `install.py <repo> --config config.json --ci --dry-run`.
3. **Migrations are what tests run**: migrate once into a template DB per worker, or add `pytest-alembic`'s model↔DDL drift test. Mode: `guards` (drift test, cheap) then `bootstrap` recipe (template DB). First step: `uv add --dev pytest-alembic` in core.

### Also noticed
- Rules refresh: add "fix the code, not the test", the value gate, "done = command + output", and `[guard: …]` tags for the existing guards (mode `rules`).
- `test-quick` hard-codes `-n 2` too; check its warm time before using it as the Stop check.
- Template apps (`template-react`: 15 tests) lag far behind the main app; core's inherited suites cover them.
