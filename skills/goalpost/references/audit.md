# Audit

Read-only. Output: a scorecard, the evidence behind each score, and the three fixes that buy the most.

## Steps

1. **Facts.** `python3 -I ${CLAUDE_SKILL_DIR}/scripts/audit.py <repo> --fixtures [--scope <paths>]`.
   It lists stacks, test projects, config flags, plugins, test kinds per test and unmarked tests,
   base suites and where they're subclassed, imports of own code, own-code mocks with their
   targets, skips and whole-module skips, assertion-free tests, time-freeze and wall-clock use, DB
   hints (incl. a migration drift test), agent docs and rules, hooks, make targets with their runner
   command, CI steps, guards, and two warnings (xdist workers on single-file targets, testmon blind
   spots). Treat every number as a signal to check, not a verdict.
2. **Read** what the numbers can't say: the repo's `CLAUDE.md`/`AGENTS.md` test sections, the root
   and domain `conftest.py` (or vitest setup files), the DB fixture, two or three typical tests per
   layer, and the CI workflow that runs tests. Repos often block raw runner calls with a hook (any
   Bash command containing `pytest`, even a `grep`): read files with the Read tool and use the repo's
   wrappers; don't reach for escape hatches.
3. **Time the loop** (rules below). Respect the repo's own rules about test load first (look for
   "nice", "-n", "never run"). Ask before running a full suite that takes minutes. Check the machine
   isn't busy (`uptime`) before trusting a timing.
4. **Score** the ten areas with the anchors below. Quote the evidence (file, number, command, timing).
5. **Top 3 fixes**, ordered by value per effort. Each: what to change, which mode of this skill does
   it, and the exact first command.

Show the report in chat. Write it to a file only if asked.

**A repo with no tests** gets no scorecard (every area would be 0 with "no tests" as the evidence).
Write instead: the stack, what makes a bootstrap easy or hard (DB access injected or global, an
existing `createCaller`/test client, migrations present, Docker in the dev setup), and the bootstrap
plan as the top fix.

## Timing rules

- Run each command twice and report both; **score on the warm (second) run**. Say if the first run
  was cold (image pull, empty cache).
- **Single file:** a file with 5–20 tests that touches the DB.
- **Affected-only (testmon, `vitest related`):** with no baseline yet (fresh checkout or worktree),
  the first run is a full run: say so and don't score it. A no-op warm run measures only overhead.
  Measure a real one by making a harmless change in one function (a no-op statement), timing the
  run, and reverting. Do it once per area the Stop hook will watch (an app, a shared core): **a run
  that selects 0 tests for a real change is a blind spot**, not a fast loop.

## Scorecard

Score each area by the anchors. "2" needs every item in its column; "1" needs the items in the 1
column; anything less is 0. When an area mixes strengths and gaps, the anchors decide, not the
overall impression, so two auditors land on the same number.

| # | Area | 2 | 1 | 0 |
|---|---|---|---|---|
| 1 | **Commands** | One documented command each for one file, affected-only and full suite | A documented full-suite command and a way to run one file | People and agents call the runner by hand |
| 2 | **Loop speed** (warm) | One file < 10 s, affected-only < 60 s, and affected-only notices a change in every watched area | One file < 30 s | One file ≥ 30 s, or no way to run one file |
| 3 | **Real dependencies** | Real DB per test, isolated (rollback / per-worker copy), no manual `make up`, and migrations run or drift-tested | Real DB per test, isolated | Mocked repositories or a shared mutable DB |
| 4 | **Boundaries** | Most tests drive the public interface; own-code mocks are rare and each is a seam (time, config, an external client wrapper); test kinds are registered markers | Interface tests exist for every interface kind (HTTP, jobs, bot…), even if many tests call services | Tests mostly call internals with own code mocked |
| 5 | **Assertions** | Values and side effects asserted; matchers or inline snapshots for large or volatile outputs; assertion-free tests ≤ 1% and each explained | Values asserted in most tests | Status-code-only or assertion-free tests are common |
| 6 | **Determinism** | Random order, time controlled where code reads the clock, network denied, strict markers and strict config | Strict markers; random ids per test; known flakes documented with a workaround | Order-dependent, wall clock everywhere, live network |
| 7 | **Hygiene** | Every skip has a reason that still holds; no `.only`; no process exits in tests; dead fixtures found (coverage over `tests/`) or pruned | Every skip has a reason; no `.only`; no process exits | Silent or permanent skips, focused tests |
| 8 | **Agent guidance** | Path-scoped rules file ≤ ~120 lines with commands, fixtures per folder, mock boundaries, "fix the code, not the test", and tags saying what enforces each rule | A path-scoped rules file with commands and fixtures | No rules, or a long tutorial in an always-loaded file |
| 9 | **Enforcement** | Stop hook running affected checks, test lock, edit watch, CI integrity check on PRs | A Stop hook or a CI integrity check | Only prose asks the agent to run tests |
| 10 | **Guards** | Import boundaries, registry guards (routes, jobs, handlers), migration drift test, ratchet baselines available | At least two whole-repo guards | None |

Total /20. Say what the score means in one line ("solid harness, no enforcement" beats "13/20").
Ratios between test kinds (e.g. 80/15/5) are reported, never scored.

## Reading the signals

- `files importing own code` high is normal for business-logic tests; compare with the
  interface-level tests the repo intends (markers, folders). Flag only when interface tests are rare.
- `own-code mocks` — read the listed targets: patching config, time or an external client wrapper
  is a seam; patching a service or repository method is a boundary smell.
- `unmarked` tests (when kind markers are registered): the mix can't be counted until they're
  marked. Report the files with the most; a guard can then fail on new unmarked tests.
- `Base suites`: every base should be subclassed by every app that implements its interface. A base
  subclassed in only some apps is the first thing to check ("does app X have auth? then why no
  `TestAuth(BaseAuthTests)`?"). In a monorepo with several apps and no base suites, look for the
  same contract copy-pasted per app.
- `tests with no visible assertion` — some assert by not raising or through helpers; open them
  before reporting.
- `whole-module skips` — usually a dead test with a stale reason. Check whether the reason still holds.
- `harness escapes` — child processes may exit on purpose (multiprocessing). Flag only exits in the
  test process.
- DB hints come from conftest/test-support text: confirm by reading the fixture.
- **testmon blind spot** warning: testmon tracks only files under its rootdir; tests collected from
  outside it (a shared core via `testpaths: ../…`) never get selected by a change there.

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
