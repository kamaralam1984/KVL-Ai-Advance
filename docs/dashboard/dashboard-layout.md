# Dashboard Layout

```text
┌ Header: breadcrumb (workspace) · title · overall status · time zone │ period: Today/7d/30d │ Refresh (last updated) ┐
├ Key metrics: 4 workspace KPIs (real)                                                                         ┤
├ Calling metrics: 5 KPIs (unavailable → phase)                                                                ┤
├ AI Calling Machine (rack LEDs + engine list, from system health)  │ System health (connected / not yet)       ┤
├ Performance chart (Workspace activity | Calls)                     │ Recent activity (load older)              ┤
└ Live calls │ Campaigns │ Quick actions                                                                         ┘
```

| Breakpoint     | Behaviour                                                                                            |
| -------------- | ---------------------------------------------------------------------------------------------------- |
| ≥ 1280 (xl)    | Two-column grids (main + 23 rem rail); KPIs 4 + 5 across                                             |
| 1024–1279 (lg) | Sidebar visible (collapsible); grids stack; bottom row 2 columns                                     |
| 768–1023 (md)  | Sidebar becomes a drawer; switcher moves to the top bar; KPIs 2–3 across                             |
| < 768          | Single column, KPIs 2 across; tables hide secondary columns; no horizontal page scroll (E2E-checked) |

Order on small screens follows priority: status → metrics → health → chart → activity → live calls → campaigns → actions.
