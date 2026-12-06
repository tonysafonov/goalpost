# Rules file

Generate or refresh the repo's agent-facing testing rules: `.claude/rules/testing.md`, path-scoped so
it loads only when Claude touches test files. If the repo keeps rules elsewhere (`AGENTS.md`,
`tests/AGENTS.md`, `.cursor/rules`), write there instead and keep one source of truth.

## Why short

Context files cost tokens on every turn and don't raise success rates by being long; instructions in
them *are* followed, so every line must earn its place. Target ≤ 80 lines, hard ceiling ~120. No repo
overview, no philosophy essay, nothing the agent can read from the code in one step.

## Inputs (gather, don't invent)

- Commands: make/package targets for one file, affected-only, full suite, snapshot update. Prefer the
  repo's wrappers; say "never call pytest/vitest directly" only if the wrapper sets env or DB.
- Fixtures per folder: `audit.py --fixtures` (conftest names + re-exports). For TS, the setup files
  and `test.extend` fixtures.
- Mock boundaries: the external systems the code calls (payment, LLM, messaging, email, analytics,
  third-party HTTP), and the fixture or fake for each.
- Markers / categories the repo uses, and their meaning. Inherited contract suites (`Base…Tests`) and the fixtures each needs.
- Real gotchas: from the existing rules, CLAUDE.md, regression-test docstrings, and failures you
  saw while timing the suite.
- Which rules are enforced: hooks installed by `harden`, guards, CI jobs.

## Template

```markdown
---
paths:
  - "<test globs, e.g. **/tests/**, **/conftest.py, **/test_*.py, **/*.test.ts>"
---

# Testing

## Run
- One file: `<cmd>` · affected: `<cmd>` · before commit: `<cmd>` (once, not in a loop)
- <env/DB note: e.g. Postgres comes from testcontainers; Docker must run, no `make up` needed>

## What to write
- Default: drive the public interface (<client fixture / bot router / worker ctx / route handler>) against the real <DB>.
- Mock only: <boundary list with the fixture for each>. Never mock own services or repositories.
- Kinds (markers): `contract` (default, through the interface) · `business_logic` (service called directly: algorithms, races) · `regression` (bug repro, docstring = date, impact, root cause). [strict markers]
- Shared contract suites: subclass `<Base…Tests>` in your folder instead of copying its tests; app-specific cases go in the subclass. [review]
- Before a new test: name the regression it catches, check whether it is a case of the nearest existing test, and watch it fail.
- Bugfix: reproduce with a failing test first, paste its red output, then fix. [review]

## When a test fails
- Fix the code, not the test. Do not edit, skip, xfail or delete a test to get green. [hook: edit watch, ci: integrity]
- If you believe the test is wrong, stop and say why with evidence. [hook: stop allows this]
- Changing an existing assertion is a behaviour change: name it in your summary.

## Fixtures (by folder)
| Folder | Fixtures |
|---|---|
| ... | ... |
Not available: <names agents tend to invent>.

## Assertions and determinism
- Assert values and side effects; use <dirty-equals / expect.any> for ids and timestamps; fill snapshots by running `<snapshot cmd>`, never by hand.
- No sleeps, wall clock, fixed ids or network. <repo-specific: random ids, parallel workers>.

## Gotchas
- <real, repo-specific, one line each>

## Done
- "Done" = the command you ran and its last lines of output. The Stop hook runs `<checks>` on changed files. [hook: stop]
```

Tags in brackets say what enforces a rule: `[hook: …]`, `[guard: <test name>]`, `[ci: <job>]`,
`[config: --strict-markers]`, `[review]`. A rule tagged `[review]` is a wish; turn it into a guard
when it keeps being broken.

## Updating an existing rules file

Keep what is true and repo-specific (fixture tables, gotchas, harness diagrams if short). Add what
is missing from the template (usually: "fix the code, not the test", the value gate, "done = output",
enforcement tags). Propose cuts for anything generic or stale, and verify every command and fixture
name against the code before writing it. Show the diff before saving.

When everything in a rich file is true and it still runs past the ceiling, cut in this order:
notes about other apps or packages (they belong in rules scoped to those paths), long inline lists
that the audit can regenerate (base-suite catalogs), then diagrams. If the per-folder fixture tables
are the bulk, split them into rules files scoped to each folder (`paths: ["apps/api/tests/payments/**"]`):
they only load where they apply.
