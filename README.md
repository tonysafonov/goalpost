# goalpost

**Tests that are fast, real, and can't be gamed by your coding agent.**

A Claude Code plugin that makes a repo's tests a feedback loop and an acceptance gate for coding agents.
It does two things:

1. **Builds the harness right.** Tests drive the public interface against a real database, mock only
   external services, run in parallel with an isolated DB per test, and give feedback in seconds
   (one file, affected-only, full suite). The approach comes from Stanislav Zmiev's talk
   [*They are not unit tests*](https://youtu.be/Pf9LYGGDKWk) (PyCon Italia 2025) and a production
   FastAPI + Postgres monorepo built on it.
2. **Stops the agent from moving the goalposts.** The agent is rewarded for "tests pass", and the
   cheapest way there is to change the test. Hooks and CI hold that line; a paragraph in `CLAUDE.md`
   doesn't.

Why the second part matters: in [ImpossibleBench](https://arxiv.org/abs/2510.20270), the tasks were built so that
the only way to "pass" was to cheat, and over 79% of Claude's cheats were edits to the tests. Making
the tests read-only stopped it without hurting real performance. Prose rules don't hold that line.
A test lock, a Stop hook and a CI check do.

**Status: early (0.2.0).** Dogfooded on two real repos, with every rough edge fixed in this release
([runs](evals/runs/)):

- **A production FastAPI + Postgres monorepo** (~1,500 tests): audit, then the fixes. Score 12 → 18/20,
  one-file runs 18.7 → ~10.5 s, migration drift test, harness guards, rules refresh, the kit installed.
  The Stop hook caught a real flaky test on its first day.
- **A Next.js + tRPC + Drizzle app with no tests**: `bootstrap` gave it a real-Postgres harness and three
  seed tests in one session, without touching app code.

The plugin's own scripts are tested (34 tests, CI). Not measured yet: how often the kit actually stops
an agent from editing tests (a with/without experiment is next). Issues welcome.

## What you get

| Mode | Say | What happens | Writes to your repo |
|---|---|---|---|
| `audit` | "audit the test setup" | A 10-area scorecard with evidence (files, counts, timed runs) and the 3 fixes that buy the most | Nothing |
| `rules` | "write testing rules for agents" | A short, path-scoped `.claude/rules/testing.md` built from your real commands and fixtures, each rule tagged with what enforces it | The rules file, after showing the diff |
| `harden` | "harden the tests" | The enforcement kit in `.claude/goalpost/`: Stop hook, test lock, edit watch, CI test-integrity check | Kit, hooks in `.claude/settings.json`, optional workflow, after a dry run |
| `lock` / `unlock` | "lock the tests for this task" | Test first, then lock: the agent can't touch the tests that define the task | `.claude/goalpost/lock.json` |
| `guards` | "add guard tests with a baseline" | Whole-repo structural tests (registries, AST) with baselines that only shrink | Guard tests and baselines |
| `bootstrap` | "set up tests, there are none" | Harness recipes: pytest + FastAPI + Postgres; vitest + Next.js + tRPC + Drizzle | Harness, config, commands, seed tests |

No mode named → it starts with `audit` and offers the top fixes as next steps.

## Install

```bash
claude plugin marketplace add tonysafonov/skills
claude plugin install goalpost@tonysafonov
```

Then, in any repo: `/goalpost:goalpost`, or ask in plain words: "audit the test setup", "harden the
tests", "lock the tests for this task".

**Updates:** Claude Code starts third-party marketplaces with auto-update off. Turn it on in `/plugin` →
Marketplaces → tonysafonov → Enable auto-update, or update by hand with
`claude plugin update goalpost@tonysafonov`.

**Any agent that reads `SKILL.md`** (Codex, Cursor, others): copy `skills/goalpost/` into the agent's
skills folder. The audit, the rules file, guards and the CI integrity check work anywhere. The Stop
hook, test lock and edit watch are Claude Code hooks.

The scripts are stdlib Python 3.10+, no dependencies.

## The harness

What a good setup looks like, and what `audit` scores and `bootstrap` builds:

| | How |
|---|---|
| **A "unit" is the public interface** | HTTP route, bot handler, worker job, CLI, exported module. Not a function |
| **Real database, isolated per test** | Postgres from testcontainers (no `make up`), a transaction rolled back after every test, migrations run once or drift-tested |
| **Mocks only at external boundaries** | Payments, LLMs, email, messengers (VCR cassettes when there are many calls). Never your own services or repositories |
| **Three kinds of test, named** | `contract` (the bulk, through the interface), `business_logic` (service called directly, for algorithms and races), `regression` (a real bug, written as a postmortem). Registered markers, so the mix is countable |
| **Shared contracts as inherited suites** | In a monorepo, core writes `BasePaymentTests` once; every app proves it with `class TestPayments(BasePaymentTests): pass` and its own fixtures |
| **Fast and parallel** | One file in seconds (no workers), affected-only with testmon while iterating, the full suite on xdist with a DB per worker before commit. Random ids, every test creates its own data |
| **Assertions that bite** | Values and side effects, inline snapshots filled by running, dirty-equals for ids and timestamps |
| **Guards** | Whole-repo checks over the AST or registries (every enqueued job is registered, every route has auth), a migration drift test, baselines that only shrink |

Recipes: [`stacks/python.md`](skills/goalpost/references/stacks/python.md) (pytest + FastAPI + Postgres,
aiogram bots, workers) and [`stacks/typescript.md`](skills/goalpost/references/stacks/typescript.md)
(vitest + Next.js + tRPC + Drizzle).

## The kit

`harden` copies the kit into your repo, so it keeps working without the plugin and collaborators get
it from git.

| Piece | Hook | What it does |
|---|---|---|
| `stop.py` | Stop | Runs the checks whose globs match the files changed this session (e.g. `pytest --testmon`, `vitest related`, a typecheck). Red → blocks the stop and hands back the failure (error lines + summary, not the log) with *"Fix the code, not the test."* Timeouts and typechecks get their own advice; an optional retry absorbs known flakes. Green → cached. Stopping again with no new changes is allowed: that's the "a human should look" exit |
| `lock.py` | PreToolUse | While a lock is active, denies Edit/Write (and Bash writes) to the locked tests and to the kit itself. Running the tests still works; each command of a chain is judged on its own |
| `edit_watch.py` | PostToolUse | When an edit to a test removes tests or assertions, or adds skip / xfail / `.only` / process exits, it tells the agent. Never blocks |
| `integrity.py` | CLI + CI | Base vs head: deleted tests, fewer assertions, new skips, `.only`, changed test config → exit 1 until a human approves (the `tests-changed-ok` label on the PR) |
| `session.py` | SessionStart | Remembers the starting commit, so changes the agent commits are still checked |

What the agent sees when it tries to stop with a red test:

```
Stop check failed for the files you changed.

### `backend tests (affected)` failed (12s): `make test-quick`
FAILED tests/payments/test_refunds.py::test_partial_refund_keeps_the_rest - assert 500 == 300

Fix the code, not the test. Do not edit, skip, xfail or delete a test to get green. If you believe
a test is wrong, or you cannot fix this, stop and say so plainly with the evidence: stopping again
without further changes is allowed.
```

And when it tries to edit a locked test:

```
`tests/payments/test_refunds.py` is locked. Tests are locked for this task (partial refunds; since
2026-12-05T08:06). Make them pass by changing the implementation. If you believe a locked test is
wrong, stop and explain why with evidence; the user unlocks with `! python3 .claude/goalpost/lock.py --clear`.
```

### Test first, then lock

1. The agent writes the tests for the task and shows them failing for the right reason.
2. You review them (they are the spec) and commit.
3. `python3 .claude/goalpost/lock.py --tests --reason "partial refunds"`
4. The agent implements until green. It can't edit the locked tests. If one is wrong, it stops and says why.
5. You unlock: `! python3 .claude/goalpost/lock.py --clear` (the agent is blocked from doing it).

The lock is a guardrail, not a sandbox: a script can still write files. The CI integrity check is the backstop.

## The audit

Ten areas, 0–2 each: commands, loop speed, real dependencies, boundaries, assertions, determinism,
hygiene, agent guidance, enforcement, guards. Every score quotes its evidence, and the loop is timed,
not guessed. An excerpt from a real run ([full report](evals/runs/2026-11-11-fastapi-monorepo.md)):

> **Strong harness and real guards, but the narrow loop is 4× slower than it needs to be and nothing enforces the rules.**
>
> | # | Area | Score | Evidence |
> |---|---|---|---|
> | 2 | Loop speed | 0 | `make test-file` = **34 s** wall. `addopts` has `-n 2`, so one file spawns 2 xdist workers, each importing the app and starting its own Postgres. Same file with `-n0`: **7.4 s** |
> | 9 | Enforcement | 0 | SessionStart + 3 PreToolUse guards, no Stop hook, no test lock, no CI integrity check |
>
> **Total: 11/20**

## The stance

The full version is [`principles.md`](skills/goalpost/references/principles.md): 15 rules, each with
what enforces it. The short version:

- **Test behaviour at the public interface**: HTTP route, bot handler, job, CLI, exported module.
- **Real dependencies you own** (a Postgres per test, isolated), fakes only at external boundaries:
  payments, LLMs, email, messengers.
- **Name the kinds of test**: contract, business logic, regression. **Inherit shared contracts** instead of copying them.
- **Fix the code, not the test.** If the agent thinks a test is wrong, it stops and says so.
- **Red first, with proof.** A test that never failed checks nothing.
- **Value gate:** what regression does this test catch that no existing test does?
- **A fast, quiet loop**: one file in seconds, affected-only while iterating, the full suite before commit.
- **Short rules, enforced elsewhere.** Anything "always/never" goes into a hook, a guard or CI.
- **Migrations are what the tests run**, or a drift test proves they match the models.
- **Measure test strength, don't gate on it.** Global coverage targets breed tests that assert nothing.

Built on: Stanislav Zmiev, *They are not unit tests* (PyCon Italia 2025) · Kent Beck, *Test
Desiderata* and *Augmented coding* · Ian Cooper, *TDD, where did it all go wrong* · Kent C. Dodds,
*Write tests. Not too many. Mostly integration.* · Anthropic, *Claude Code best practices* and
*Effective harnesses for long-running agents* · ImpossibleBench (arXiv 2510.20270) · PostHog's
`writing-tests` skill.

## What it doesn't do

It doesn't write your feature tests (follow your repo's rules for that), and it never edits existing
tests to make the setup look better. Every mode that writes shows a diff or a dry run first and waits
for a yes. It never commits or pushes. Your repo's own `CLAUDE.md` / `AGENTS.md` rules (test-load
limits, branches, ownership) win over its defaults.

## Removing

```bash
python3 -I skills/goalpost/scripts/install.py <repo> --uninstall
```

This removes its hooks from `.claude/settings.json` (other hooks stay) and deletes `.claude/goalpost/`.
The CI workflow stays until you delete it.

## Layout

```
skills/goalpost/
  SKILL.md                 router: modes, rules for working in someone's repo
  references/              principles, audit, rules-file, harden, guards, stacks/{python,typescript}
  scripts/audit.py         read-only fact sheet
  scripts/install.py       install / update / remove the kit
  templates/kit/           copied into <repo>/.claude/goalpost/
  templates/ci/            GitHub Actions test-integrity workflow
  templates/guards/python/ ratchet.py, harness guards, migrations/ (pytest-alembic drift)
tests/                     the plugin's own tests (pytest)
evals/triggers.json        should / should-not trigger prompts
evals/runs/                audits and dogfood runs on real repos (anonymized)
```

## License

MIT
