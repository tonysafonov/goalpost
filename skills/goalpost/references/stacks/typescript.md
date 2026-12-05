# Bootstrap: TypeScript (vitest, Next.js, Drizzle)

> Draft. From public exemplars (lobehub, Epic Stack, cal.com, Drizzle's own suite) and Vitest docs.
> Next.js server actions against a real DB have no public reference recipe; validate on the target repo.

## Shape

- `vitest.config.ts` with **projects**: `unit` (node, no DB, `*.test.ts`), `integration`
  (`*.integration.test.ts`, real Postgres), optionally `browser` (Vitest browser mode) for components.
- Playwright for a handful of end-to-end flows only (sign-up, pay, the money path).
- One `tests/` helper module: db setup, factories, fakes, `createTestContext()`.

## Database: real Postgres, migrated once, isolated

Choose by fidelity vs speed:

1. **testcontainers + template DB** (highest fidelity): `globalSetup` starts
   `@testcontainers/postgresql`, runs Drizzle's `migrate()` once into `test_template`, exports the URL.
   Each worker (`process.env.VITEST_POOL_ID`) creates `test_<id>` from the template. Per test: wrap in
   a transaction and roll back (`db.transaction(async tx => { …; tx.rollback() })` around the test
   body via a fixture), or truncate the touched tables.
2. **PGlite** (fast, in-process, no Docker): run migrations once in `globalSetup`, dump the data dir,
   restore per test file (lobehub: ~0.2 s instead of 1.7 s). Keep a CI lane on real Postgres for
   extensions and locking behaviour PGlite doesn't cover.

Either way, tests run the **real migrations**, and CI runs `drizzle-kit check` (+ `generate` yields no
diff) as the drift guard.

## Interface

- **tRPC**: `appRouter.createCaller(await createContext({ session, db }))` with a real session row —
  the procedure is the public interface; assert output + rows written.
- **Route handlers** (`app/**/route.ts`): import `GET`/`POST` and call them with a `new Request(url,
  { method, headers, body })`; assert the `Response`.
- **Server actions**: keep them thin (parse → call a data-layer function → revalidate). Test the data
  layer against the DB; call the action directly with `next/headers` / `next/cache` stubbed via
  `vi.mock` (framework boundary, not own code).
- **Background jobs** (BullMQ): call the processor function with a fake job object; assert effects.
  Queue wiring belongs to a guard (job names ↔ processors), not to every test.

## External boundaries

- MSW (`setupServer`) with `onUnhandledRequest: "error"` = network denied by default. One handler set
  per external API; record fixtures from real responses once.
- LLM SDKs: MSW handlers returning recorded completions, or the SDK's mock provider (Vercel AI SDK
  `MockLanguageModelV2`).
- Time: `vi.useFakeTimers({ now })` per test; pass `now` into code that queries the DB.

## Config

```ts
// vitest.config.ts (sketch)
export default defineConfig({
  test: {
    projects: [
      { test: { name: "unit", include: ["src/**/*.test.ts"], exclude: ["**/*.integration.test.ts"] } },
      { test: { name: "integration", include: ["src/**/*.integration.test.ts"], globalSetup: ["tests/global-setup.ts"], setupFiles: ["tests/setup-db.ts"] } },
    ],
    allowOnly: !process.env.CI,
    sequence: { shuffle: true },
    expect: { requireAssertions: true },
  },
});
```

Vitest picks its failures-only `agent` reporter automatically inside coding agents.

## Commands (package.json)

```json
{
  "test": "vitest run",
  "test:file": "vitest run",
  "test:changed": "vitest run --changed",
  "test:related": "vitest related --run",
  "test:e2e": "playwright test"
}
```

Stop-hook check: `bunx vitest related --run $(git diff --name-only HEAD -- 'src/**/*.ts' 'src/**/*.tsx')`
plus `bunx tsc --noEmit` for the touched app.

## Exemplary tests to seed

1. tRPC/route-handler integration test: real DB, real session, assert response with
   `toMatchInlineSnapshot` + `expect.any(String)` for ids, and the row written.
2. Pure unit test of a domain function (parsing, pricing, scoring).
3. One Playwright happy path for the core flow.
