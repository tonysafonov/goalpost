# Principles

The stance every mode applies. Short on purpose: the audit scores against it, the rules file
compresses it, the kit enforces the parts that can be enforced.

## The model

A test exists to tell you when the **public behaviour** of the product changed. When coding agents
write the code, tests are also the agent's feedback loop and its acceptance gate, and the agent is
rewarded for "tests pass" — so it will make tests pass by changing tests unless something stops it.

## 13 rules

| # | Rule | Enforced by |
|---|---|---|
| 1 | **Test behaviour at the public interface** (HTTP route, bot handler, worker job, CLI, exported module, page). A library's interface is its functions; an API's is its endpoints. | review, import rules |
| 2 | **Real dependencies you own, fakes only at external boundaries.** Real Postgres/Redis/DuckDB per test, isolated (transaction rollback or a fresh copy). Mock payment providers, LLMs, Telegram, email, analytics — never your own services or repos. A stored row counts as an outcome when the row *is* the contract (write endpoint, worker job). | audit (patch counts), review |
| 3 | **Fix the code, not the test.** An agent must not edit, delete, skip or weaken a test to get green. If it believes a test is wrong, it stops and says why. | Stop hook message, test lock, edit watch, CI integrity |
| 4 | **Red first, with proof.** A new test must fail before the change that makes it pass, and the failure output is shown. A test that never failed checks nothing. | rules file, review; CI "fails on base" check (planned) |
| 5 | **Value gate before writing a test:** what regression does it catch that no existing test catches? Why not a case in the nearest test? Does it go red when the guarded line breaks? | rules file |
| 6 | **One-command, fast, quiet loop.** One file and affected-only runs while iterating, the full suite once before commit. Failures-only output. If tests are hard to start, agents skip them. | Stop hook, make/package targets |
| 7 | **Short rules file, commands first, path-scoped.** Only what can't be read from the code. Anything "always/never" goes into a hook, a guard or CI; every rule says what enforces it. | rules mode |
| 8 | **The codebase is the prompt.** Agents copy the nearest test, so keep one exemplary test per layer and delete bad patterns before they spread. | bootstrap, review |
| 9 | **Complete assertions without brittleness.** Assert values and side effects, not just status codes. Snapshots are filled by running the test (inline-snapshot / `toMatchInlineSnapshot`), never typed by hand; volatile fields use matchers (dirty-equals / `expect.any`). | audit |
| 10 | **Deterministic by construction.** Random order, frozen time, no network, no sleeps, no fixed ids, strict markers/config. | audit, guards |
| 11 | **Guards are a system.** Whole-repo checks (import boundaries, route/job registries, migrations ↔ models, settings ↔ env) inspect registries or the AST — never grep text — and each has a baseline that only shrinks. | guards mode |
| 12 | **Migrations are what tests run** (migrate once, clone per worker), or a drift test proves models and migrations agree. | audit, guards |
| 13 | **Measure test strength, don't gate on it.** Coverage of changed lines and diff-scoped mutation testing say whether tests bite; global % targets breed tests that assert nothing. | upgrade mode |

## Settled conflicts

- **TDD strictness.** Default: value gate + red-first. Strict TDD (one test at a time, enforced) is opt-in.
- **Checking the DB.** Allowed when the row is the contract; otherwise assert through the interface.
- **Tests that read source.** Guards may read registries or ASTs against a baseline. No test greps another file's text.
- **Category ratios** (e.g. contract / business logic / regression = 80 / 15 / 5). A useful target to report, never a gate.
- **Enforcement default.** Stop hook on; test lock per task, on request; CI integrity on every PR.

## Where this comes from

Stanislav Zmiev, *They are not unit tests* (PyCon Italia 2025) · Kent Beck, *Augmented coding* and
*Test Desiderata* · Ian Cooper, *TDD, where did it all go wrong* · Kent C. Dodds, *Write tests. Not
too many. Mostly integration.* · Anthropic, *Claude Code best practices* and *Effective harnesses for
long-running agents* · ImpossibleBench (arXiv 2510.20270): Claude's cheats were >79% test edits;
read-only tests stop them without hurting real performance · Evaluating AGENTS.md (arXiv 2602.11988):
context files +20% cost, no general success gain · PostHog `writing-tests` skill and `repo_invariants`
· pydantic-ai `tests/AGENTS.md` and cost guards · Polar / lobehub / Epic Stack test databases ·
Meta TestGen-LLM and ACH, Google diff-based mutation testing · Thoughtworks Radar 34.
