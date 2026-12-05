# Audit

Read-only. Output: a scorecard, the evidence behind each score, and the three fixes that buy the most.

## Steps

1. **Facts.** `python3 -I ${CLAUDE_SKILL_DIR}/scripts/audit.py <repo> --fixtures`. It lists stacks,
   test projects, config flags, plugins, marker usage, imports of own code, `patch()` targets,
   skips, assertion-free tests, DB hints, agent docs and rules, hooks, make targets, CI steps,
   guards. Treat every number as a signal to check, not a verdict.
2. **Read** what the numbers can't say: the repo's `CLAUDE.md`/`AGENTS.md` test sections, the root
   and domain `conftest.py` (or vitest setup files), the DB fixture, two or three typical tests per
   layer, and the CI workflow that runs tests.
3. **Time the loop.** Respect the repo's own rules about test load first (some forbid parallel
   suites or full runs on a laptop; look for "nice", "-n", "never run"). Then time one single-file
   run and the affected-only run if one exists. Ask before running a full suite that takes minutes.
4. **Score** the ten areas below 0 / 1 / 2. Quote the evidence (file, number, command, timing).
5. **Top 3 fixes**, ordered by value per effort. Each: what to change, which mode of this skill does
   it, and the exact first command.

Show the report in chat. Write it to a file only if asked.

## Scorecard

| # | Area | 2 = good | 0 = missing |
|---|---|---|---|
| 1 | **Commands** | One documented command each for: one file, affected-only, full suite | People and agents call the runner by hand |
| 2 | **Loop speed** | One file < 10 s, affected < 60 s (warm) | Minutes for any feedback |
| 3 | **Real dependencies** | Real DB per test, isolated (rollback / clone); migrations run or drift-tested; no `make up` needed | Mocked repositories, shared mutable DB, `create_all` with no drift check |
| 4 | **Boundaries** | Most tests drive the public interface; mocks only external systems; internal `patch()`/`vi.mock('./…')` rare and justified; test kinds named (contract / business logic / regression markers) and the mix reported; shared interfaces covered by inherited suites | Tests call internals and patch own modules; unnamed mix; the same contract copy-pasted per app |
| 5 | **Assertions** | Values and side effects asserted; snapshots + matchers for large outputs; ~no assertion-free tests | Status-code-only tests, assertion-free tests, hand-written giant JSON |
| 6 | **Determinism** | Random order, frozen time, network denied, `--strict-markers`/`--strict-config` (or vitest equivalents) | Order-dependent, wall clock, live network |
| 7 | **Hygiene** | Every skip has a reason; no `.only`; no process exits in tests; tests dir covered by coverage or pruned | Silent skips, focused tests, dead fixtures |
| 8 | **Agent guidance** | Short path-scoped rules file: commands, fixtures per folder, mock boundaries, "fix code not tests"; one exemplary test per layer | No rules, or a long tutorial nobody follows |
| 9 | **Enforcement** | Stop hook runs affected checks; test lock available; edit watch; CI integrity check on PRs | Only prose asks the agent to run tests |
| 10 | **Guards** | Import boundaries, registry guards (routes, jobs, handlers), migration drift, ratchet baselines | None |

Total /20. Say what the score means in one line ("solid harness, no enforcement" beats "13/20").

## Reading the signals

- `files importing own code` high is normal for business-logic tests; compare with the
  interface-level tests the repo intends (markers, folders). Flag only when interface tests are rare.
- `patch() targets: N own-code` — read each: patching an external client wrapper is fine; patching
  a service or repo method is a boundary smell.
- `tests with no visible assertion` — some assert through helpers or `pytest.raises` in fixtures;
  open them before reporting.
- `harness escapes` — child processes may exit on purpose (multiprocessing). Flag only exits in the
  test process.
- DB hints come from conftest/test-support text: confirm by reading the fixture.
- `inherited suite classes` > 0: check that the base classes live outside `tests/`, need only fixtures
  the subclass folders provide, and that every app implementing the interface subclasses them. In a
  monorepo with several apps and 0 inherited suites, look for the same contract copy-pasted per app.

## Report shape

```markdown
## Test setup audit: <repo> (<date>)
<one-line verdict>

| # | Area | Score | Evidence |
|---|---|---|---|
...
**Total: N/20**

### Top 3 fixes
1. **<fix>** — <why, with the number>. Mode: `harden` / `rules` / `guards` / `bootstrap`. First step: `<command>`.
2. ...
3. ...

### Also noticed
- <smaller items, one line each>
```
