# Refresh Strategy

No realtime transport exists yet (it arrives with live calling, Phase 7), so widgets **poll**. Every request is owned by one component (`features/dashboard/control-center.tsx`) — no widget fetches twice.

| Widget                                                          | Interval                   | Why                                  |
| --------------------------------------------------------------- | -------------------------- | ------------------------------------ |
| System health (header, machine, health panel share one request) | 30 s                       | Operational status should be current |
| Key metrics                                                     | 60 s                       | Aggregates change slowly             |
| Recent activity                                                 | 60 s                       | —                                    |
| Activity chart                                                  | 120 s                      | Daily/hourly buckets                 |
| Live calls                                                      | 10 s                       | Real in-flight calls (Phase 6)       |
| Calls chart                                                     | 120 s                      | Same cadence as the activity chart   |
| Campaigns                                                       | load + manual refresh only | Static "not available" payload       |

Rules (`usePolled`):

- Polling **pauses when the tab is hidden** and refreshes immediately when it becomes visible.
- Every widget shows **"Updated hh:mm"**; it turns **"Stale · last updated"** if the last attempt failed or data is older than 2.5 intervals. Old data stays visible (marked stale) rather than disappearing.
- The **Refresh** button refetches every widget; the period selector refetches period-based widgets. The selected period is remembered per browser.
- Request keys include the **tenant ID** (and range): data from another workspace or period is discarded, never shown. Switching workspace is a full page load (Phase 3), which also resets all polling.
- 401 responses redirect to sign-in (session expired); other errors show a safe message with retry.
- Reduced motion: the refresh spinner and chart transitions are disabled under `prefers-reduced-motion`.

When realtime ships, live calls and health will move to WebSocket events on `tenant.<id>.*` channels (ADR-305), re-subscribing on workspace switch; polling stays as the fallback.
