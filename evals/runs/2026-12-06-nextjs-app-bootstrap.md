## Bootstrap: a production Next.js + tRPC + Drizzle + Postgres app with no tests (2026-12-05)

Next.js 16 (App Router), tRPC 11, Drizzle, Postgres, better-auth. No tests, no CI. goalpost 0.1.1
`bootstrap` with the TypeScript recipe (then a draft), one agent session, local branch only.

### Result

- **Audit: 0/20**, a bootstrap repo. Cheap to bootstrap: the DB client connects lazily from
  `DATABASE_URL`, `appRouter.createCaller` was already used server-side, 11 Drizzle migrations.
- **Harness, no app code changed:** vitest 4 with `unit` and `integration` projects; testcontainers
  Postgres (production major), migrations applied once into a template, a cloned DB per worker,
  TRUNCATE before each test; network denied by stubbing `fetch`; `test` / `test:file` / `test:related`.
- **Three seed tests, 21 cases**, each proven to bite (break the guarded line → red → revert): a tRPC
  procedure with real DB rows, auth (no cookie / forged cookie / real session via a real sign-up), and
  a pure domain rule with an invariant over reference data.
- Warm run ~4.5 s for the whole suite (cold 11.6 s with the image pull); one unit file 0.6 s.
  `next build` and lint clean.

### What the recipe got wrong (all fixed in 0.2.0's `stacks/typescript.md`)

1. No vitest version: the latest major failed `ERESOLVE` against the auth library's peer range.
   `--legacy-peer-deps` would have passed locally and broken `npm ci` in the deploy Dockerfile.
2. "Wrap each test in a transaction" doesn't work when procedures import a module-level `db`.
   Per-worker database + TRUNCATE does, without mocking own code.
3. `createContext({ session, db })` isn't how real apps build context: they take `{ headers }` and
   resolve the session inside. A real sign-up → `Set-Cookie` → `Cookie` header gives a real session.
4. Config details: `.mts` without `"type": "module"`, the `@/` alias, `extends: true` per project,
   `project.provide()`/`inject()` for the template URL, `drop database … with (force)` for pools left
   by the previous file.
5. Missing: `next build` type-checks `tests/` (a type error there breaks the deploy), a lockfile
   review (dev installs bumped shared transitive packages), and `docker info` before starting.
