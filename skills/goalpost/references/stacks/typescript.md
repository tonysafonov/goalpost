# Bootstrap: TypeScript (vitest, Next.js, tRPC, Drizzle)

> Validated once, on a production Next.js 16 + tRPC 11 + Drizzle + Postgres + better-auth app with no
> tests (vitest 4, testcontainers 12): harness, three seed tests, all green and proven to bite, no app
> code changed. Other shapes (Prisma, server actions without tRPC, Bun) are from public exemplars
> (lobehub, Epic Stack, cal.com): validate on the target repo.

## Before installing

- **Docker:** `docker info`. testcontainers needs a running daemon; the first run pulls the image.
- **Vitest major:** check the peer ranges of the libraries already installed (`npm ls`,
  `npm view <auth/ORM lib> peerDependencies`). An auth or ORM library that declares
  `peerOptional vitest "^2 || ^3 || ^4"` makes the latest major fail with `ERESOLVE`. Pick the newest
  major they accept. **Never `--legacy-peer-deps`** when a Dockerfile runs `npm ci`: the local install
  passes and the deploy build breaks.
- **How the app reaches its DB:** a module-level `db` imported by procedures (common in Next.js), or
  a `db` passed through the context. That decides isolation (below).
- **`next build` type-checks the tests.** Next's tsconfig usually includes `**/*.ts`, so a type error
  in `tests/` breaks the production build. Say so to the owner: keep the coupling (tests can't rot
  silently) or exclude `tests/` from `tsconfig.json` and add a separate `tsc -p tests` step.

## Shape

```
vitest.config.mts          # .mts when package.json has no "type": "module" (else a Vite warning per run)
tests/
  support/
    global-setup.ts         # integration only: container, migrations once into a template
    db.ts                   # integration setupFiles: a DB per worker, cleanup before each test
    no-network.ts           # root setupFiles: network denied
    context.ts              # real sign-up → cookie → caller
    factories.ts            # insertX() with realistic values
  unit/                     # pure functions, no DB, < 1 s
  integration/              # procedures / route handlers against the real DB
  README.md                 # commands, folders, the exemplars, the rules
```

A top-level `tests/` keeps app folders untouched and works whether the app lives in `src/` or in
`app/ lib/ server/` at the root.

## Database: real Postgres, migrated once, isolated

1. **globalSetup** (integration project only, so unit files don't wait for a container): start
   `@testcontainers/postgresql` with the production Postgres major, run the real migrations once
   (`drizzle-orm/<driver>/migrator` `migrate()` from `./drizzle`) into a template database, close
   that connection (a template with open connections can't be cloned), and hand the URL to workers
   with `project.provide("pgTemplateUrl", url)` plus
   `declare module "vitest" { interface ProvidedContext { pgTemplateUrl: string } }`. Env vars set in
   globalSetup are not the documented way to reach workers.
2. **Per worker** (setupFiles, `inject("pgTemplateUrl")`): `drop database if exists test_w<VITEST_POOL_ID>
   with (force)`, then `create database … template <template>`, and point the app at it
   (`process.env.DATABASE_URL`) before its first query. `with (force)` (Postgres ≥ 13) matters: with
   `isolate: true` each test file re-imports the app, and the previous file's pool is still connected.
3. **Per test:**
   - `db` passed through the context → open a transaction in a fixture, hand the `tx` in, roll back.
   - `db` is a module-level singleton → you can't hand it a transaction without changing app code or
     mocking your own module. Truncate instead: `truncate <all public tables> restart identity cascade`
     in `beforeEach`. With a couple of dozen tables it costs next to nothing.
4. Drift guard (`drizzle-kit check`, `generate` yields no diff) belongs in CI: leave it to `guards` /
   `harden` if the repo has no CI yet.

**PGlite** instead of Docker (in-process, fast): migrations once, dump the data dir, restore per file
(lobehub). Keep a real-Postgres lane for extensions and locking.

## Interface

- **tRPC:** build the context the way a request does. Most apps' `createTRPCContext` takes
  `{ headers }` and resolves the session inside via the auth library, so give it a real cookie:
  ```ts
  // better-auth: a real user, account and session, plus whatever the sign-up hooks write
  const { headers, response } = await auth.api.signUpEmail({ body: { name, email, password }, returnHeaders: true });
  const cookie = headers.getSetCookie().map((l) => l.split(";")[0]).join("; ");
  const caller = appRouter.createCaller(await createTRPCContext({ headers: new Headers({ cookie }) }));
  ```
  Assert the output and the rows written. Unauthenticated: no cookie, and a forged one.
- **Route handlers** (`app/**/route.ts`): call the exported `GET`/`POST` with
  `new Request(url, { method, headers, body })`; assert the `Response`.
- **Server actions:** keep them thin (parse → data-layer function → revalidate). Test the data layer
  against the DB; call the action with `next/headers` / `next/cache` stubbed (framework boundary).
- **Background jobs** (BullMQ): call the processor with a fake job object; assert effects.

## External boundaries

- **Network denied:** if the app's only egress is `fetch` (OpenAI, Resend and most SDKs today),
  stub it in a root setup file: `vi.stubGlobal("fetch", (input) => Promise.reject(new Error("network is off in tests: " + String(input))))`.
  No dependency needed. Move to MSW (`onUnhandledRequest: "error"`) when tests need faked responses
  for many endpoints.
- **Blank the external keys** in `test.env` (`OPENAI_API_KEY: ""`, `RESEND_API_KEY: ""`) so the app takes
  its own no-key paths. Vitest doesn't read `.env.local`; put what the app needs (auth secret, base URL)
  in `test.env`.
- **LLMs:** recorded completions via MSW, or the SDK's mock model (Vercel AI SDK `MockLanguageModelV2`).
- **Time:** `vi.useFakeTimers({ now })`; pass `now` into code that queries the DB.

## Config

```ts
// vitest.config.mts
import { fileURLToPath } from "node:url";
import { defineConfig } from "vitest/config";
const root = fileURLToPath(new URL(".", import.meta.url));

export default defineConfig({
  resolve: { alias: [{ find: /^@\//, replacement: `${root}/` }] }, // tsconfig's @/*; the regex skips @trpc/…
  test: {
    sequence: { shuffle: true },
    expect: { requireAssertions: true },
    allowOnly: !process.env.CI,
    silent: "passed-only",                       // logs only for failing tests (vitest ≥ 3)
    setupFiles: ["tests/support/no-network.ts"],
    env: { BETTER_AUTH_SECRET: "test-secret-0123456789abcdef", OPENAI_API_KEY: "", RESEND_API_KEY: "" },
    projects: [
      { extends: true, test: { name: "unit", include: ["tests/unit/**/*.test.ts"] } },
      { extends: true, test: { name: "integration", include: ["tests/integration/**/*.test.ts"],
          globalSetup: ["tests/support/global-setup.ts"], setupFiles: ["tests/support/db.ts"] } },
    ],
  },
});
```

`extends: true` is what lets the root `setupFiles` and `env` reach each project. For the alias,
`vite-tsconfig-paths` works too.

## Commands (package.json)

```json
{
  "test": "vitest run",
  "test:file": "vitest run --no-file-parallelism",
  "test:related": "vitest related --run"
}
```

`vitest related` exits 0 when no test depends on the given files, so a Stop hook can call it on any
change. Stop check: `npm run test:related -- <changed files>` for the repo's real source folders
(`app/**`, `lib/**`, `server/**`) plus `npx tsc --noEmit` with `"kind": "typecheck"`. Use the repo's
package manager (`npm`/`pnpm`/`bun`), not a different one.

## Exemplary tests to seed

1. **Integration, a real procedure:** real sign-up, call through the caller, assert the output and
   the rows (`toEqual([{ storyId, userId, createdAt: expect.any(Date) }])`: Drizzle returns `Date`,
   and ids known in the test read better than a snapshot). Plus: the not-found path writes nothing.
2. **Integration, auth:** no cookie → `UNAUTHORIZED`; a forged cookie → `UNAUTHORIZED`; a real session
   → the user's own data.
3. **Unit, a domain rule:** pure function, table of cases, plus an invariant over real reference data
   (e.g. "no catalog tag is blocked by the filter").

Inline snapshots are for large outputs. Playwright is a later step: it needs a dev server and seed
data; name the cost when proposing it.

## After installing

- Prove each seed test bites: break the line it guards, watch it fail, revert.
- Diff the lockfile for **version changes of packages that were already there** (dev installs can
  bump shared transitive deps such as `postcss`), then run `npm run build` and `npm run lint`.
- Report the first (cold, image pull) and second (warm) run times.
