# ADR-002 — Frontend Stack

- **Status:** Proposed — awaiting project-owner review
- **Date:** 2026-11-29

## Decision

| Concern         | Choice                                                                   | Pinned version |
| --------------- | ------------------------------------------------------------------------ | -------------- |
| Framework       | Next.js App Router (Turbopack build, `output: "standalone"`)             | 16.4.6         |
| UI runtime      | React                                                                    | 19.3.1         |
| Language        | TypeScript, `strict` + `noUncheckedIndexedAccess`                        | **6.0.3**      |
| Styling         | Tailwind CSS v4 with CSS-first `@theme` tokens                           | 4.3.5          |
| Motion          | `motion` (the Framer Motion package, `motion/react`)                     | 14.14.0        |
| Validation      | Zod (env config, API contracts; forms later with React Hook Form)        | 4.6.7          |
| Icons           | lucide-react                                                             | 1.84.0         |
| Lint            | ESLint 10 + `eslint-config-next` (core-web-vitals, typescript, jsx-a11y) | 10.16.0        |
| Format          | Prettier                                                                 | 3.10.1         |
| Unit tests      | Vitest + Testing Library + jsdom                                         | 5.1.2          |
| E2E             | Playwright (desktop / tablet / mobile projects)                          | 1.65.1         |
| Package manager | pnpm workspace                                                           | 12.21.0        |

Exact versions are pinned in `apps/web/package.json` and `pnpm-lock.yaml`.

### Compatibility notes

- **TypeScript 7 was rejected for now.** `typescript-eslint` 8.74 supports `>=4.8.4 <6.1.0`, so TS 6.0.3 is the newest compatible release. Revisit when typescript-eslint supports TS 7.
- React Hook Form is not installed yet: Phase 1 has no real forms. It will be added in Phase 2 (auth forms).

## Conventions

- Server Components by default; `"use client"` only for interactive or stateful pieces.
- Feature code goes in `features/<area>`, reusable primitives in `components/ui`, shell in `components/shell`.
- Public config is validated (`lib/config/env.ts`). Only `NEXT_PUBLIC_*` values may reach the browser. They are inlined at build time and must never be secret.
- Accessibility: every icon-only control has an accessible name. Disabled controls expose _why_ through `aria-describedby`. Status is never shown by colour alone. Reduced motion is honoured globally.
- Security headers are set in `next.config.ts` (nosniff, frame-deny, referrer policy, permissions policy). A full CSP is deferred to Phase 20 hardening.

## Consequences

- - Modern, well-supported stack. Static prerendering for the shell.
- − Tailwind v4 and ESLint 10 are recent majors, so some community plugins may lag.
