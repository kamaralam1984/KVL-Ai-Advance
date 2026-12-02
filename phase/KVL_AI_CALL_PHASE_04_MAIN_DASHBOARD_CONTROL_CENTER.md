# KVL AI CALL — Phase 04: Main Dashboard / Control Center
## Detailed Implementation Specification

**Project:** KVL AI CALL  
**Phase:** 04 of 20  
**Phase Name:** Main Dashboard — Control Center  
**Dependencies:** Phase 01 (Project Foundation), Phase 02 (Authentication & Security), and Phase 03 (Multi-Tenant SaaS System) must be completed, tested and approved.  
**Objective:** Build the central, responsive KVL AI CALL Control Center: a polished, operational dashboard that gives users a live overview of calling operations, campaign activity, AI/telephony infrastructure status, performance metrics, recent activity and quick actions. The dashboard must use real data and clearly distinguish live metrics from illustrative or unavailable data.

> **Design direction:** KVL AI CALL should look and feel like a sophisticated physical telephony/AI machine and operations console—not a generic AI-themed dashboard. Use a deliberate industrial hardware-inspired visual language, precise typography, restrained animation, layered panels, functional indicators and real interaction. Avoid excessive gradients, glowing effects, floating AI orbs, generic generated-looking cards and decorative animations that obscure operations.

> **Phase completion rule:** Phase 4 is complete only after the Control Center is implemented against real tenant-scoped APIs, its metrics are verified, responsive and accessibility checks pass, and QA/sign-off is complete. Static mock data must not be presented as live system status.

---

# 1. Phase 4 Goals

By the end of this phase:

- [ ] Control Center layout and navigation shell are implemented.
- [ ] Dashboard data is tenant-scoped.
- [ ] KPI widgets display verified backend data.
- [ ] Call/campaign operational status is visible where data exists.
- [ ] AI, telephony and system-health status widgets are connected to real health/status sources.
- [ ] Recent activity feed works.
- [ ] Dashboard time/date range filters work.
- [ ] Dashboard widgets handle loading, empty, error and unavailable states.
- [ ] Quick actions are implemented and permission-aware.
- [ ] Responsive design is tested on desktop, tablet and mobile.
- [ ] Realtime updates are implemented where supported; polling intervals are documented otherwise.
- [ ] Data refresh and tenant switching behave safely.
- [ ] Dashboard interactions are keyboard accessible.
- [ ] Tests, performance checks and documentation are complete.

---

# 2. Scope

## In Scope

- Dashboard/Control Center.
- Authenticated application shell.
- Sidebar navigation foundation.
- Header/top navigation foundation.
- Tenant/workspace indicator and switcher integration.
- KPI cards and operational overview.
- Campaign overview widgets (initial or placeholder states until Phase 13).
- Live-call monitor panel (only actual live-call data; functional full calling features arrive later).
- Call engine/system status widget.
- AI subsystem health/status widget, based on actual health endpoints.
- Recent activity feed.
- Dashboard charts using real data or explicitly marked empty states.
- Quick action buttons.
- Dashboard filtering and refresh.
- Tenant-scoped API.
- Loading/error/empty states.
- Responsive and accessibility behavior.
- Dashboard QA and documentation.

## Not In Scope Yet

- Full CRM/lead management (Phase 5).
- Telephony-provider integration and number management (Phase 6).
- Functional dialer (Phase 7).
- AI real-time voice engine (Phase 8).
- AI knowledge training (Phase 9).
- Full AI Agent builder (Phase 10).
- Voice Studio (Phase 11).
- Campaign creation and execution (Phase 13).
- Auto-dialer (Phase 14).
- Human agent calling operations (Phase 15).
- Full call intelligence (Phase 16).
- Workflow automation (Phase 17).
- Advanced analytics/reporting (Phase 18).

Dashboard widgets for later modules may show a truthful “Not configured”, “Coming in Phase X”, “No data yet”, or “Service not connected” state. Do not invent operational data or expose nonfunctional controls as completed features.

---

# 3. Dashboard Product Vision

The Control Center is the user's primary operational interface.

It should feel like a central control room for a real AI calling system:
- Operational.
- Professional.
- Dense but readable.
- Clear hierarchy.
- Fast to navigate.
- Trustworthy.
- Responsive.
- Designed for extended daily use.

The dashboard should help the user answer:

1. What is happening in my workspace right now?
2. Are calling and AI services healthy?
3. How many calls have been made and what are the outcomes?
4. Are campaigns running, paused or awaiting setup?
5. What needs my attention?
6. What activity happened recently?
7. How do I quickly start the next task?

---

# 4. UI/UX Design System Direction

## 4.1 Visual Concept

Create a **Telecom Operations Console / Physical Machine Control Center** visual style.

Inspiration categories:
- Professional telecom switching equipment.
- Server and network operations consoles.
- Industrial control interfaces.
- Premium enterprise call-center hardware.
- Modern aviation/mission-control instrument panels.

Do not copy a specific commercial product's interface.

## 4.2 Visual Design Principles

- Use structured grid layouts and consistent spacing.
- Strong typography hierarchy.
- Restrained use of accent colors.
- Functional status indicators.
- Clear borders and panel hierarchy.
- Avoid unnecessary glassmorphism.
- Avoid excessive gradient backgrounds.
- Avoid repetitive AI-generated-looking cards.
- Avoid decorative “AI brain” graphics that do not convey actual system data.
- Avoid fake 3D hardware imagery that dominates the usable dashboard.
- Use real charts and data visualizations.
- Prefer concise labels and meaningful tooltips.
- Keep animation purposeful and short.
- Maintain contrast and readability.

## 4.3 Design Tokens

Create or extend design tokens for:

- Background surfaces.
- Sidebar.
- Header.
- Panel surfaces.
- Panel borders.
- Text primary/secondary.
- Accent colors.
- Status colors.
- Spacing.
- Radius.
- Shadows.
- Typography.
- Motion duration/easing.
- Responsive breakpoints.

Suggested status semantics:
- Green: operational/healthy.
- Amber: warning/degraded.
- Red: error/offline.
- Blue: informational/active.
- Grey: inactive/unknown.

Status colors must not be the only indicator. Use text/icon labels as well.

## 4.4 Animation

Use subtle, functional animation:

- Sidebar transitions.
- Panel entry only when appropriate.
- Chart transitions.
- Live status indicator pulse.
- Activity-feed updates.
- Progress transitions.
- Loading skeletons.
- Button feedback.
- Active-call elapsed-time display, only when the backend supports active call data.

Rules:
- Respect reduced-motion settings.
- Avoid constant distracting animation.
- Avoid fake signal/wave animation when there is no real audio or live call.
- Do not animate metrics as if data changed when it did not.
- Do not simulate server activity.

---

# 5. Main Application Shell

## 5.1 Left Sidebar

Implement a navigation sidebar with:

- KVL AI CALL brand/wordmark.
- Control Center.
- AI Call Machine / operational view, if distinct and implemented.
- Dialer (Phase 7; disabled or clearly marked until available).
- Campaigns (Phase 13; disabled or setup placeholder until available).
- CRM & Leads (Phase 5).
- AI Agents (Phase 10).
- AI Brain (Phase 9).
- Voice Studio (Phase 11).
- Call Flow / IVR (later phase).
- Automation (Phase 17).
- Call Recordings (Phase 16).
- Analytics & Reports (Phase 18).
- Telecom & Numbers (Phase 6).
- Team & Agents.
- Billing & Plans (Phase 19).
- Settings.

The sidebar must reflect actual implemented functionality. For future modules, navigation can be present as a roadmap-aware disabled item, placeholder or restricted page—but must not imply features are functional.

## 5.2 Sidebar Behavior

- Collapsible.
- Responsive.
- Current page active state.
- Tooltips for collapsed mode.
- Keyboard navigation.
- Role/permission-aware items.
- Tenant-aware navigation.
- Mobile drawer behavior.
- No layout overflow.

## 5.3 Header / Top Navigation

Include:
- Workspace switcher.
- Page title/breadcrumb.
- Dashboard refresh control.
- Time/date filter where relevant.
- Notifications placeholder or real system.
- Help/support entry.
- User menu.
- Profile/account settings.
- Logout.

Do not show unread notification counts unless backed by real data.

---

# 6. Dashboard Layout

Recommended layout at desktop:

1. Header/top bar.
2. Dashboard title and status summary.
3. Main KPI strip.
4. Operational status and live activity panels.
5. Campaign/call overview.
6. Performance chart.
7. Recent activity.
8. Quick actions.

The layout must adapt at tablet/mobile. Panel order and density should be optimized for smaller screens.

---

# 7. KPI Cards

Create a KPI card system with the following metrics when their data source exists:

## 7.1 Calls Today
- Total calls initiated today.
- Optional comparison with previous period.
- Tooltip explaining metric definition.

## 7.2 Connected Calls
- Number of calls successfully connected.
- Connection rate only if numerator/denominator definitions are clear.

## 7.3 Interested Leads
- Qualified/interested outcomes only when outcome classification is implemented.
- Until then, display an explicit unavailable or no-data state.

## 7.4 Appointments/Demos Booked
- Display only when booking data exists.
- Later-phase feature may be shown as unavailable.

## 7.5 Call Cost / Usage
- Show actual provider or usage billing data only.
- Clearly indicate currency and reporting period.
- Do not fabricate cost-per-call values.

## 7.6 Additional KPI Options
- Active campaigns.
- Live calls.
- Calls queued.
- Failed calls.
- Minutes used.
- Workspace credits/usage, if billing is implemented.

### KPI Requirements

- Data source documented.
- Tenant scope verified.
- Reporting period.
- Definition.
- Loading state.
- Error state.
- Empty state.
- Trend comparison logic documented.
- No misleading percentages.

---

# 8. System Health / Machine Status Panel

Create a compact system status panel that resembles an operational console.

Possible components, only when implemented and measurable:

- API status.
- Database health.
- Redis health.
- Queue worker status.
- Telephony-provider connection.
- Voice engine status.
- Speech-to-text status.
- Text-to-speech status.
- AI model/provider status.
- Realtime/WebSocket status.

Each status must have:
- Status label.
- Last updated time.
- Health source.
- Safe diagnostic details where appropriate.
- Loading/error state.

Statuses:
- Operational.
- Degraded.
- Offline.
- Not configured.
- Unknown.

Never expose sensitive infrastructure information to ordinary tenant users. Tenant-visible status should be safe and limited to services relevant to their operations.

---

# 9. Live Calls Monitor

Build the dashboard-level live-call monitor as a summary widget.

Potential columns:
- Call/lead identifier (masked or permitted display).
- Caller/agent profile, if available.
- Call direction.
- Call status.
- Duration.
- Campaign or source, if available.

Statuses may include:
- Connecting.
- Ringing.
- Connected.
- On hold.
- Ending.

Requirements:
- Show only actual call data.
- Tenant isolation.
- Access controls.
- Refresh/realtime behavior.
- Empty state.
- No fake call rows.
- Click-through to details only when a real destination exists.

The full call-control experience is Phase 7/15.

---

# 10. Recent Activity Feed

Create an activity-feed widget.

Possible activity types, as modules become available:
- Workspace created/updated.
- Member invited/added/removed.
- Campaign created/started/paused (Phase 13).
- Lead imported (Phase 5).
- Call completed (Phase 6 onward).
- AI agent updated (Phase 10).
- Knowledge source trained (Phase 9).
- Appointment booked (later phase).
- Security event (only appropriate, non-sensitive event types).

Requirements:
- Tenant-scoped.
- Chronological ordering.
- Pagination or load-more.
- Event timestamp.
- Actor where appropriate.
- Event type.
- Safe details.
- Empty state.
- Access control.

Do not expose private security details, sensitive data or raw call content in a general activity feed.

---

# 11. Call Performance Chart

Create an operational chart, using real data when available.

Possible charts:
- Calls per hour.
- Call outcome breakdown.
- Call volume by day.
- Connected vs failed calls.
- Minutes consumed.

Requirements:
- Time range selector.
- Data aggregation API.
- Tenant-scoped data.
- Correct timezone handling.
- Empty state.
- Tooltip.
- Accessible summary of the chart.
- Avoid misleading axis scales or undefined percentages.

Initial dashboard may show a clearly labeled empty-state chart if calling data is not yet available.

---

# 12. Campaign Overview Widget

This widget is a dashboard summary, not a campaign-management implementation.

Possible information:
- Campaign name.
- Status.
- Total leads.
- Progress.
- Calls attempted.
- Connections.
- Campaign summary.

Requirements:
- Show only campaigns from later-phase implementation when available.
- Use real backend data.
- Tenant isolation.
- Click-through to campaign page only if implemented.
- Clearly show no-campaign state.
- No simulated progress.

---

# 13. Quick Actions

Create a permission-aware quick-action section.

Potential actions:
- Create campaign (Phase 13).
- Add/import leads (Phase 5).
- Open dialer (Phase 7).
- Create AI agent (Phase 10).
- Train AI Brain (Phase 9).
- Configure phone number (Phase 6).
- Invite team member (if membership management is available).
- View reports (Phase 18).

Requirements:
- Actions must work or be clearly marked unavailable.
- Do not use inert buttons.
- Permission checks.
- Safe navigation.
- Appropriate confirmation for sensitive actions.
- Action success/error feedback.

---

# 14. Dashboard API & Backend Aggregation

Prefer a dashboard aggregation endpoint or a documented set of efficient endpoints.

Illustrative endpoints:

| Endpoint | Method | Purpose |
|---|---|---|
| `/api/v1/dashboard/overview` | GET | Tenant-scoped KPI overview |
| `/api/v1/dashboard/system-health` | GET | Safe subsystem status |
| `/api/v1/dashboard/live-calls` | GET | Current live-call summary |
| `/api/v1/dashboard/activity` | GET | Recent activity |
| `/api/v1/dashboard/call-chart` | GET | Call trend chart data |
| `/api/v1/dashboard/campaign-summary` | GET | Campaign overview, when implemented |
| `/api/v1/dashboard/refresh` | POST | Optional refresh action, if needed |

Exact routes and payloads should follow Phase 1 API conventions.

## API requirements

- Tenant context validation.
- Authorization.
- Query/filter validation.
- Pagination.
- Timezone handling.
- Efficient aggregation.
- Cache policy.
- Error handling.
- Data-source definitions.
- Tests.

Avoid a single expensive endpoint that scans large datasets. Use efficient aggregation and indexes.

---

# 15. Data Definitions & Metrics

Document exact definitions before displaying metrics.

Examples:
- **Call initiated:** A call attempt created by the system/provider.
- **Connected call:** A call event classified as connected according to the provider's event mapping.
- **Call completed:** A call ended with a finalized outcome/event.
- **Live call:** A call currently in an active state according to authoritative call state.
- **Campaign progress:** Must have a documented denominator and counting rule.
- **Conversion:** Must be defined by the product and actual outcome workflow before display.

Metric definitions may change as call modules are developed. Document version/changes when necessary.

---

# 16. Realtime & Refresh Strategy

Choose a documented strategy per widget.

Options:
- WebSocket/realtime events.
- Server-sent events where appropriate.
- Polling.
- Manual refresh.

Requirements:
- Avoid unnecessary polling.
- Use appropriate refresh intervals.
- Handle disconnects.
- Handle stale data.
- Display last-updated timestamp.
- Reconnect safely.
- Avoid tenant context leakage on reconnect.
- Reset subscriptions when tenant changes.
- Respect reduced-motion settings.

Realtime call events are not implemented until the underlying calling modules are ready.

---

# 17. Frontend Structure

Suggested:

```text
apps/web/
├── app/
│   └── (protected)/
│       └── control-center/
│           └── page.tsx
├── features/
│   └── dashboard/
│       ├── components/
│       │   ├── dashboard-header/
│       │   ├── kpi-strip/
│       │   ├── system-health/
│       │   ├── live-calls/
│       │   ├── activity-feed/
│       │   ├── call-chart/
│       │   ├── campaign-summary/
│       │   └── quick-actions/
│       ├── hooks/
│       ├── services/
│       ├── schemas/
│       └── types/
├── components/
│   └── app-shell/
│       ├── sidebar/
│       ├── header/
│       └── workspace-switcher/
├── lib/
└── tests/
```

Adapt to existing conventions from Phase 1.

---

# 18. Backend Structure

Suggested:

```text
apps/api/app/
├── api/
│   └── v1/
│       └── endpoints/
│           └── dashboard.py
├── schemas/
│   └── dashboard.py
├── services/
│   └── dashboard_service.py
├── repositories/
│   └── dashboard_repository.py
├── core/
│   └── tenant_context.py
└── tests/
```

Adapt to the backend architecture established in Phase 1. Do not duplicate tenant-context logic from Phase 3.

---

# 19. Testing Plan

## 19.1 Dashboard Data
- KPI values match source records.
- Reporting period is correct.
- Timezone handling.
- Empty data.
- Error state.
- Loading state.
- Stale data handling.

## 19.2 Tenant Isolation
- Tenant A cannot see Tenant B dashboard metrics.
- Tenant A cannot see Tenant B live-call rows.
- Tenant A cannot see Tenant B activity.
- Tenant A cannot see Tenant B campaigns.
- Tenant switching refreshes all data.
- Dashboard cache is tenant-scoped.

## 19.3 System Health
- Healthy service.
- Degraded service.
- Offline service.
- Unknown status.
- Last-updated timestamp.
- Sensitive health data is not exposed.

## 19.4 UI & Responsiveness
- Desktop.
- Tablet.
- Mobile.
- Collapsed sidebar.
- Mobile drawer.
- Loading skeletons.
- Error/empty states.
- Overflow.
- Keyboard navigation.
- Screen-reader labels.
- Reduced motion.

## 19.5 Performance
- Dashboard load performance measured.
- Aggregation queries reviewed.
- API response size reviewed.
- Database indexes checked.
- Polling/realtime resource usage checked.
- Cache behavior tested.
- No repeated unnecessary requests.

## 19.6 Quick Actions
- Valid navigation.
- Permission denial.
- Disabled/unavailable state.
- Error handling.
- No inert controls.

---

# 20. Implementation Subphases

## Subphase 4.1 — Dashboard UX & Design System
- [ ] Review Phase 1–3 architecture and UI conventions.
- [ ] Define Control Center visual direction.
- [ ] Define layout and responsive behavior.
- [ ] Define design tokens.
- [ ] Define sidebar and header navigation.
- [ ] Define widget grid.
- [ ] Define motion/reduced-motion rules.
- [ ] Review design.

**Evidence:** Approved layout and UI design implementation plan.

## Subphase 4.2 — App Shell & Navigation
- [ ] Implement sidebar.
- [ ] Implement header.
- [ ] Implement workspace switcher integration.
- [ ] Implement permission-aware navigation.
- [ ] Implement responsive behavior.
- [ ] Implement active state.
- [ ] Implement mobile navigation.
- [ ] Test.

**Evidence:** App shell works on supported screen sizes.

## Subphase 4.3 — Dashboard API & Data Definitions
- [ ] Define metric contracts.
- [ ] Define data-source mapping.
- [ ] Implement tenant-scoped aggregation.
- [ ] Implement filters.
- [ ] Implement efficient queries.
- [ ] Implement caching if justified.
- [ ] Test.

**Evidence:** Dashboard API verified against test data.

## Subphase 4.4 — KPI Strip
- [ ] Implement KPI cards.
- [ ] Connect to real APIs.
- [ ] Implement trend logic.
- [ ] Implement loading/error/empty states.
- [ ] Validate definitions.
- [ ] Test.

**Evidence:** KPI data and definitions verified.

## Subphase 4.5 — System Health
- [ ] Implement health/status sources.
- [ ] Implement status mapping.
- [ ] Implement last-updated display.
- [ ] Implement safe diagnostics.
- [ ] Implement unknown/degraded/offline states.
- [ ] Test.

**Evidence:** Health widget reflects authoritative service data.

## Subphase 4.6 — Live Calls & Activity
- [ ] Implement live-call summary.
- [ ] Implement activity feed.
- [ ] Implement permissions.
- [ ] Implement tenant filtering.
- [ ] Implement refresh/realtime behavior.
- [ ] Implement empty states.
- [ ] Test.

**Evidence:** Live/activity data verified and tenant isolation passes.

## Subphase 4.7 — Chart & Campaign Overview
- [ ] Implement chart data API.
- [ ] Implement chart visualization.
- [ ] Implement filters.
- [ ] Implement campaign summary if campaign data exists.
- [ ] Implement empty/unavailable states.
- [ ] Test.

**Evidence:** Chart and summary use verified data.

## Subphase 4.8 — Quick Actions
- [ ] Define available actions.
- [ ] Implement action routing.
- [ ] Implement permission checks.
- [ ] Implement unavailable states for future features.
- [ ] Test.

**Evidence:** All visible quick actions work or are clearly marked unavailable.

## Subphase 4.9 — QA, Performance & Sign-Off
- [ ] Run unit tests.
- [ ] Run API tests.
- [ ] Run integration tests.
- [ ] Run tenant isolation tests.
- [ ] Run responsive tests.
- [ ] Run accessibility checks.
- [ ] Run performance checks.
- [ ] Fix critical/high defects.
- [ ] Document.
- [ ] Complete sign-off report.

**Evidence:** Phase 4 completion report.

---

# 21. Documentation Deliverables

- `docs/dashboard/control-center-overview.md`.
- `docs/dashboard/dashboard-layout.md`.
- `docs/dashboard/metric-definitions.md`.
- `docs/dashboard/dashboard-api.md`.
- `docs/dashboard/dashboard-refresh-strategy.md`.
- `docs/ui/design-tokens.md` or update existing design-system documentation.
- `docs/ui/app-shell.md`.
- `docs/testing/dashboard-test-plan.md`.
- Updated README, where needed.

---

# 22. Phase 4 Acceptance Criteria

- [ ] Dashboard design and layout are implemented.
- [ ] App shell/navigation works.
- [ ] Workspace switcher is integrated.
- [ ] Dashboard APIs are tenant-aware.
- [ ] KPI definitions are documented.
- [ ] KPI cards use verified data.
- [ ] System-health statuses are truthful.
- [ ] Live-call panel uses actual data or a truthful empty state.
- [ ] Activity feed uses actual data or a truthful empty state.
- [ ] Chart uses actual data or a truthful empty state.
- [ ] Campaign widget uses actual data or a truthful unavailable state.
- [ ] Quick actions work or are clearly unavailable.
- [ ] Tenant isolation tests pass.
- [ ] Tenant switching refreshes dashboard data.
- [ ] Responsive UI works.
- [ ] Accessibility checks are completed.
- [ ] Performance checks are completed.
- [ ] Documentation is complete.
- [ ] No critical/high Phase 4 defects remain.

---

# 23. Developer Execution Rules

1. Read the Master Roadmap and Phase 1, 2 and 3 completion reports.
2. Work only within Phase 4 scope.
3. Use the established tenant context from Phase 3.
4. Do not hardcode or fabricate metrics.
5. Do not use mock data in production UI.
6. Clearly label unavailable features.
7. Do not expose sensitive infrastructure or customer data.
8. Do not create inert buttons or false live indicators.
9. Respect permission checks.
10. Use the project's existing design and architecture unless a reviewed change is necessary.
11. Use migrations if database changes are required.
12. Document architectural deviations.
13. Report changed files, tests, data verification, accessibility and performance results.
14. Do not begin Phase 5 until Phase 4 has been reviewed and approved.

---

# 24. Developer Completion Report Template

```markdown
# Phase 4 Completion Report

## Status
- [ ] Complete
- [ ] Incomplete

## Dashboard design
- ...

## App shell and navigation
- ...

## Implemented widgets
- ...

## Data sources and metric definitions
- ...

## Files changed
- ...

## API endpoints
- ...

## Tenant isolation
- ...

## Realtime/refresh strategy
- ...

## Testing
| Test | Result | Notes |
|---|---|---|
| KPI data validation | | |
| Tenant isolation | | |
| Workspace switching | | |
| System health | | |
| Live calls | | |
| Activity feed | | |
| Chart | | |
| Responsive UI | | |
| Accessibility | | |
| Performance | | |

## Issues remaining
- ...

## Deviations
- ...

## Evidence
- ...

## Sign-off recommendation
- [ ] Ready for Phase 5
- [ ] Not ready for Phase 5
```

---

## Phase 4 Definition of Done

Phase 4 is complete only when the Control Center is implemented with verified tenant-scoped data, its widgets and navigation are functional, responsive/accessibility/performance checks are completed, and the completion report is approved.

**Next phase:** Phase 05 — CRM & Lead Management. Phase 5 must not begin until Phase 4 sign-off.
