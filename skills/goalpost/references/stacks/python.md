# Bootstrap: Python (pytest)

> Draft. Distilled from a production FastAPI + aiogram + Postgres harness and public exemplars
> (Polar, pydantic-ai, Litestar, the FastAPI template). Validate on the target repo before trusting it.

## Shape

```
tests/                      # or src/<pkg>/tests/, one folder per domain
  conftest.py               # root: env, network deny, app import guard
  <domain>/conftest.py      # domain harness: db_session, client, auth, fakes for this domain
  guards/                   # ratchet.py, baselines/, test_guard_*.py
```

Fixtures are per folder: a test sees its folder's conftest and the ones above. Keep a domain's
harness in its folder; share building blocks from one `testing/` module, imported explicitly.

## Database: real Postgres, migrated once, isolated per test

1. Session scope: start `testcontainers` `PostgresContainer("postgres:16-alpine")` (no `make up` needed;
   Docker must run). Under xdist, one container per run is enough; give each worker its own database.
2. Migrate **once**: run `alembic upgrade head` into a template database, then
   `CREATE DATABASE test_<worker> TEMPLATE test_template` per worker (Polar's pattern). If the repo
   uses `create_all`, keep it only together with a migration drift guard (`pytest-alembic`).
3. Per test: open a connection, begin a transaction, bind the session with
   `join_transaction_mode="create_savepoint"` (SQLAlchemy 2), roll back on teardown. Code under test
   may commit; the outer transaction still discards it.
4. Things that really commit (background workers with their own pool) need explicit table cleanup;
   list the tables in the fixture.

## Interface fixtures

- HTTP: `httpx.AsyncClient(transport=ASGITransport(app=app))`; override dependencies (`get_session`,
  `get_redis`, external clients) in a fixture and **restore** `app.dependency_overrides` on teardown.
- Auth: a helper that produces a real credential (signed init data, session cookie, token) rather
  than overriding the current-user dependency.
- Bot (aiogram): feed `Update`s through the real `Dispatcher` with a recording session/bot fake;
  assert on the methods sent.
- Worker: call the job function with a context built like production (real DB pool, fake externals).

## External boundaries

- Network denied by default (`pytest-socket` or an autouse fixture patching the HTTP client
  transport); each external system gets one fake/recording fixture.
- HTTP APIs and LLMs: `respx` for a few calls; `vcrpy` / `pytest-recording` cassettes for many
  (filter auth headers; pin recorded facts in the test body, never edit cassettes by hand).
- Time: `time-machine` (or freezegun). Remember Postgres `now()` doesn't freeze: pass `now=` into code.

## Config (pyproject.toml)

```toml
[tool.pytest.ini_options]
addopts = ["--strict-markers", "--strict-config", "-p", "randomly", "-q"]
xfail_strict = true
markers = ["slow: >1s or subprocess; deselect with -m 'not slow'"]
asyncio_mode = "auto"
asyncio_default_fixture_loop_scope = "session"
```

Plugins: `pytest-xdist` (parallel), `pytest-testmon` (affected-only), `pytest-randomly`,
`dirty-equals` + `inline-snapshot`, `polyfactory` for data, `pytest-alembic` for migrations.

## Commands (make or just)

```make
test:        ## full suite, parallel
	ENV_FILE=.env.test uv run pytest -n auto
test-quick:  ## affected by the change (testmon); first run in a fresh checkout runs everything
	ENV_FILE=.env.test uv run pytest --testmon -n auto
test-file:   ## make test-file file=tests/x/test_y.py[::name]
	ENV_FILE=.env.test uv run pytest $(file) -n0
```

## Exemplary tests to seed (one per layer)

1. Interface test: create data through the API or a factory, call the endpoint with the client,
   assert status + body with `snapshot()` and dirty-equals, and assert the side effect (row, enqueued
   job, message sent to the fake).
2. Business-logic test: call the service directly for an algorithm or a race
   (`asyncio.gather` against a locked row).
3. Regression test: docstring with date, impact, root cause; fails on the old code.
