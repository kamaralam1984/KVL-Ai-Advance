# Phase 4 Completion Report — Main Dashboard / Control Center

- **Date:** 2026-11-30
- **Spec:** `phase/KVL_AI_CALL_PHASE_04_MAIN_DASHBOARD_CONTROL_CENTER.md`
- **Authorization:** the project owner instructed (2026-11-30) to continue through Phases 5–8 after Phase 4 without pausing for sign-off between phases. Formal ADR approvals from Phases 1–3 remain outstanding.

## Status

- [x] **Complete** — implemented against real tenant-scoped APIs; metrics verified against source records; responsive, accessibility (axe-core) and performance checks pass locally.
- [ ] GitHub CI run (no remote configured).

## Dashboard design

Telecom operations console: dark shell, light instrument panels, hardware-style status LEDs that light **only from real health checks**, tabular numerals, restrained motion (`motion-safe` only). Layout: header with status summary and period/refresh controls → workspace KPIs → calling KPIs (unavailable, with phase) → AI Calling Machine + System health → Performance chart + Recent activity → Live calls, Campaigns, Quick actions. See `docs/dashboard/dashboard-layout.md`.

Accessibility fixes found by axe and applied app-wide: primary `#2f7cf6`→`#2a6fe6` (white text 3.94→4.65:1), success-ink `#13804a`→`#107443` (badges 4.49→5.25:1), shell-surface variant for tabs.

## App shell and navigation

Collapsible sidebar (icon rail with tooltips + accessible names, remembered per browser), mobile drawer, workspace switcher (sidebar / top bar / drawer), active state incl. sub-routes, Help & support dialog, notifications stay disabled (no system → no fake count), user menu with account links. Settings is a live module; quick actions deep-link into settings tabs (`?tab=`).

## Implemented widgets

| Widget                 | Data                                                                                                                                   |
| ---------------------- | -------------------------------------------------------------------------------------------------------------------------------------- |
| Header status summary  | Overall roll-up of connected services                                                                                                  |
| Key metrics (4 live)   | Active members, New members (trend), Pending invitations, Workspace activity (trend); role-restricted where permission is missing      |
| Calling metrics (5)    | Calls, Connected, Interested, Demos booked, Call cost → `unavailable` + phase (6/6/16/17/19)                                           |
| AI Calling Machine     | Rack LEDs and engine list driven by `/system-health`                                                                                   |
| System health          | API, Database (latency), Workspace data isolation (RLS), Email delivery (SMTP probe) live; 7 future services "not connected · Phase N" |
| Performance chart      | Workspace activity per hour/day in workspace tz, accessible summary + data table; Calls tab unavailable (Phase 6)                      |
| Recent activity        | Safe, role-filtered tenant events, load older                                                                                          |
| Live calls / Campaigns | Truthful `available:false` from the API (Phase 7 / 13), no rows                                                                        |
| Quick actions          | 4 working links (permission-filtered) + 6 future actions disabled with reason                                                          |

## Data sources and metric definitions

`docs/dashboard/metric-definitions.md` (version `2026-11-30.1`, also returned by the API). Calendar-aligned periods in the workspace time zone; trend = previous equal window, absolute change only.

## API endpoints

`GET /api/v1/tenants/{id}/dashboard/{overview,chart,system-health,activity,live-calls,campaigns}` — `dashboard.read`, Phase 3 tenant context, RLS. Details: `docs/dashboard/dashboard-api.md`. No migrations were needed (existing indexes cover all queries).

## Tenant isolation

Tenant B receives 404 on all six of Tenant A's dashboard routes; B's KPIs, chart and feed contain only B's events; suspended workspaces get 403; client request keys include the tenant ID; switching workspaces is a full reload (Phase 3).

## Realtime/refresh strategy

Polling (no realtime transport until Phase 7): health 30 s, KPIs 60 s, activity 60 s, chart 120 s, static widgets on demand; paused while the tab is hidden; per-widget "Updated hh:mm" and stale marker; one request per resource. `docs/dashboard/dashboard-refresh-strategy.md`.

## Testing

| Test                | Result | Notes                                                                                                     |
| ------------------- | ------ | --------------------------------------------------------------------------------------------------------- |
| KPI data validation | ✅     | Values equal SQL counts; trend window verified                                                            |
| Tenant isolation    | ✅     | 6 routes × outsider → 404; data excludes other tenants                                                    |
| Workspace switching | ✅     | Tenant-keyed requests + full reload (E2E from Phase 3 still green)                                        |
| System health       | ✅     | All five states + roll-up; no hosts/ports/roles in payload; SMTP check cached                             |
| Live calls          | ✅     | Truthful unavailable payload, no rows                                                                     |
| Activity feed       | ✅     | Ordering, pagination, role filtering, no emails                                                           |
| Chart               | ✅     | Time-zone bucketing (00:10 local → today), zero-fill, accessible table                                    |
| Responsive UI       | ✅     | Desktop/tablet/mobile, no horizontal overflow                                                             |
| Accessibility       | ✅     | axe WCAG 2.1 AA: 0 serious/critical on 4 pages × 3 viewports                                              |
| Performance         | ✅     | `/overview` 30d median < 300 ms; page DCL ≈ 0.1–0.5 s, slowest dashboard call ≈ 0.16–0.3 s (local Docker) |

Totals: API **144 passed** (+12), web unit **75 passed**, Playwright **33 passed / 10 skipped** (desktop-only journeys), smoke 10/10, ruff/mypy/eslint/tsc/prettier clean, pip-audit + pnpm audit clean, gitleaks 0 findings.

## Issues remaining

- Calling, campaign, outcome and cost metrics await Phases 6–19 (by design).
- Realtime updates await Phase 7 (polling documented).
- Lighthouse-style lab scoring not run (no Lighthouse in the toolchain); timings measured via the Navigation/Resource Timing APIs instead.
- Local E2E runs serially due to the machine's exhausted RAM/swap (see Phase 2).
- CI not yet run on GitHub.

## Deviations

| Spec                                                              | Done                                                      | Why                                                                         |
| ----------------------------------------------------------------- | --------------------------------------------------------- | --------------------------------------------------------------------------- |
| `/api/v1/dashboard/*`                                             | `/api/v1/tenants/{id}/dashboard/*`                        | ADR-302: explicit, validated tenant in the path                             |
| `/dashboard/refresh` POST                                         | Not created                                               | Client refetch is sufficient; no server-side refresh state                  |
| Call performance chart                                            | Workspace-activity chart (real) + Calls tab (unavailable) | No call data exists; the chart infrastructure is real and tested            |
| Phase 1 placeholder widgets (Active call, Quick dialer, AI Brain) | Removed                                                   | Replaced by quick actions and system health; avoids non-functional controls |
| Session-scoped "recent activity" (Phase 1)                        | Replaced by tenant audit feed                             | Real, persistent data                                                       |

## Evidence

Docs: `docs/dashboard/*`, `docs/ui/app-shell.md`, `docs/ui/design-tokens.md`, `docs/testing/dashboard-test-plan.md`. Screenshot (local): desktop Control Center showing live workspace KPIs, unavailable calling KPIs, operational health, activity chart and feed, quick actions.

Files: API `app/services/dashboard_service.py`, `app/schemas/dashboard.py`, `app/api/v1/endpoints/dashboard.py`, `app/api/v1/router.py`, `tests/test_dashboard.py`. Web `features/dashboard/*`, `components/machine/machine-panel.tsx`, `components/shell/{shell-context,help-menu,sidebar,top-bar,workspace-switcher}.tsx`, `components/navigation/nav-item.tsx`, `components/ui/tabs.tsx`, `features/tenants/workspace-settings.tsx`, `app/(app)/providers.tsx`, `app/(app)/(workspace)/control-center/page.tsx`, `lib/api/{client,contracts}.ts`, `styles/tokens.css`, tests (`control-center`, `shell`, `helpers`, `setup`), `e2e/{dashboard,smoke,auth}.spec.ts`, `package.json` (+`@axe-core/playwright`). Removed: `features/control-center/*`, `features/system-status/{system-status-panel,recent-activity}.tsx`.

## Sign-off recommendation

- [x] Ready for Phase 5 (proceeding per owner instruction; Phase 1–4 ADRs still need formal approval).
