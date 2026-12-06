# Harden

Install the enforcement kit so the rules don't depend on the agent remembering them.

## What gets installed

`.claude/goalpost/` in the target repo (copied, so the repo owns it and works without this plugin):

| File | Hook / use | Does |
|---|---|---|
| `session.py` | SessionStart | Remembers the commit the session started from, so committed changes are still checked |
| `stop.py` | Stop | Runs the configured checks whose globs match files changed this session. Red → blocks the stop and hands back the failure (error lines + the runner's summary, ANSI stripped) with advice that fits the check: "fix the code, not the test" for tests, "don't silence the check" for typechecks, "a timeout is not a result" for timeouts. Green → cached, no re-run on an unchanged tree. Stopping again with no new changes after a failure is allowed: that's the "a human should look" exit. Runs one check at a time across sessions (file lock) |
| `lock.py` | PreToolUse (`--hook`) + CLI | While `lock.json` exists: denies Edit/Write to locked test paths and to the kit/settings, and Bash commands that write to them. Each command in a chain (`;`, `&&`, `\|\|`, `\|`) is judged on its own, so a test run that names a locked file passes but `make test …; sed -i … test_x.py` doesn't. Only the user can clear the lock |
| `edit_watch.py` | PostToolUse | When an edit to a test file removes tests/assertions or adds skip/xfail/`.only`/process exits, adds a note to Claude's context. Never blocks |
| `integrity.py` | CLI + CI | Base vs head (or working tree): deleted tests, fewer tests or assertions, new skips, `.only`, changed test config → exit 1 until a human approves |
| `config.json` | — | Globs and checks (below) |

Optional: `.github/workflows/test-integrity.yml` (`--ci`), which runs `integrity.py` on every PR; the
`tests-changed-ok` label approves an intended weakening.

## Config

```json
{
  "base": "dev",
  "tests": ["**/tests/**", "**/test_*.py", "**/conftest.py", "**/*.test.ts", "**/*.spec.ts", "core/testing/**"],
  "test_config": ["**/pytest.ini", "**/vitest.config.*", "**/playwright.config.*", "**/.coveragerc"],
  "stop": {
    "enabled": true,
    "checks": [
      {"name": "backend tests (affected)", "when": ["apps/api/**/*.py"], "run": "make test-quick APP=api", "timeout": 300, "retry": 1},
      {"name": "core tests", "when": ["core/**/*.py"], "run": "make test-file APP=api file=../../../core/tests", "timeout": 300},
      {"name": "web typecheck", "when": ["apps/web/**/*.{ts,tsx}"], "run": "cd apps/web && pnpm typecheck", "timeout": 180, "kind": "typecheck"}
    ]
  }
}
```

Globs: `**/` = any folders, `*` = within one folder, `{a,b}` = alternatives.

- `tests` drives the lock, edit watch and integrity counts. **Add the directories of inherited base
  suites** (the audit's "Base suites" list): they rarely match `test_*.py`, and without them a base
  suite can be weakened without a flag.
- `test_config` changes always fail CI until a human adds the `tests-changed-ok` label. Keep it to
  files that change rarely. `conftest.py` is a judgement call: in a repo where every domain folder
  has its own conftest that changes with features, keep conftests in `tests` only (lockable,
  counted) so ordinary PRs don't need the label. `pyproject.toml` holds pytest config next to
  versions and dependencies, so watching it flags every release: leave it out and rely on review.
- `base`: the branch PRs target. Local `integrity.py` runs compare against it (CI uses the PR's base).
- `kind`: `tests` (default) or anything else (`typecheck`, `lint`); it picks the advice in the
  failure message. `retry`: re-run a failing check N times before blocking, for suites with known
  flakes (it doubles the cost of a real failure, so 1 at most).

## Choosing Stop checks

- **Affected-only and fast** (aim < 60 s warm): pytest-testmon (`make test-quick`), `vitest related
  <files> --run` / `vitest --changed`, a single package's tests, typecheck of the touched app. The
  full suite belongs in CI and in "before commit", not in every stop.
- **Prove every `when` glob triggers tests.** For each glob, make a harmless change in one function
  under it and run the check: it must select at least one test. testmon tracks only files under its
  rootdir, so in a monorepo where an app's run also collects a shared core (`testpaths: ../../core/…`),
  a core change selects nothing and the check is green without running anything. Give such an area
  its own check (the core's tests directly, as above), or the audit's warning stays true.
- **Cold starts.** With no testmon baseline (a fresh clone or worktree), the first affected-only run
  is the full suite. If single-file targets run without workers (`-n0`), that cold run is slow too:
  let the target pick workers by baseline, e.g. in make
  `$(if $(wildcard backend/.testmondata),-n0,-n 2)`. Size `timeout` for the cold run.
- **Dependency changes** (lockfile, pyproject) make testmon re-select everything. Expect one long
  Stop run after them.
- **Respect the repo's load rules**: if CLAUDE.md says `nice -n 15`, `-n 2`, or "never run suites from
  several agents", put that into the command. The kit already serialises its own runs.
- **One check per app/area**, `when` scoped to that area, so a docs edit runs nothing.
- **Ordered cheapest first**; a failing check stops the rest (`"stop_on_fail": false` to run all).
- Check the command works from the repo root in a clean shell before configuring it.

## Steps

1. Read the audit (or run it). Draft `config.json` from the repo's real commands.
2. `python3 -I ${CLAUDE_SKILL_DIR}/scripts/install.py <repo> --config <file> [--ci [--ci-name <file>]] --dry-run`
   — show the plan, the merged hook list and the config to the user. Existing hooks are kept; ours
   are recognised by the kit path. Name the workflow after the repo's convention (`--ci-name`); in a
   repo that syncs a public copy, check the name isn't excluded from it.
3. On approval, run without `--dry-run`. Check `git status`: kit files, `.claude/settings.json`, the
   workflow. `state/` and `lock.json` are git-ignored.
4. **Verify by simulation** (no need to wait for a real session):
   - `echo '{"session_id":"t","source":"startup"}' | CLAUDE_PROJECT_DIR=<repo> python3 -I .claude/goalpost/session.py`
   - break one line under **each** `when` glob, then `echo '{"session_id":"t"}' | CLAUDE_PROJECT_DIR=<repo> python3 -I .claude/goalpost/stop.py` → expect `{"decision": "block", …}` naming the right check; restore.
   - green and cache: make a harmless change (a no-op statement) in a watched file, run `stop.py` → no output and a `state/t.green` file; run it again → instant (cached). Restoring a file to the base alone proves nothing: with no changed files the hook returns before running anything.
   - lock: also try a chained command (`<test run>; sed -i … <locked test>`) → expect a deny.
   - `python3 .claude/goalpost/lock.py --tests --reason demo`, then pipe an Edit payload for a test file into `lock.py --hook` → expect a deny; `lock.py --clear`.
   - `python3 .claude/goalpost/integrity.py` → "Nothing weakened" on a clean branch.
   Remove the `t.*` files from `state/` afterwards (`state/run.lock` can stay: it's git-ignored).
5. Tell the user: hooks load in **new** sessions; commit the kit so collaborators get it; add the
   repo's maintainers as CODEOWNERS of test globs and `test_config` files if they want PR review on them.

## The lock workflow ("test first, then lock")

1. Agent writes the tests for the task and runs them: they fail for the expected reason (paste output).
2. Human reviews the tests (they are the spec), commits them.
3. `python3 .claude/goalpost/lock.py --tests --reason "<task>"` (or specific paths).
4. Agent implements until green. It cannot edit the locked tests; if one is wrong, it stops and explains.
5. Human unlocks: `! python3 .claude/goalpost/lock.py --clear` (the agent is blocked from doing it).

The lock is a guardrail, not a sandbox: a script can still write files. CI integrity is the backstop.

## Removing

`python3 -I ${CLAUDE_SKILL_DIR}/scripts/install.py <repo> --uninstall` removes our hooks from
`.claude/settings.json` (others stay) and deletes `.claude/goalpost/`. The CI workflow stays until
deleted by hand.
