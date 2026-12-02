# Control Center Overview (Phase 4)

The Control Center (`/control-center`) is the workspace's operational home. It answers:

| Question                             | Widget                                | Data today                                                                             |
| ------------------------------------ | ------------------------------------- | -------------------------------------------------------------------------------------- |
| What is happening right now?         | Header status summary · Key metrics   | Real workspace metrics; calling metrics marked unavailable                             |
| Are calling and AI services healthy? | AI Calling Machine · System health    | Real checks (API, database, data isolation, email); engines "not connected" with phase |
| How many calls and what outcomes?    | Calling metrics · Performance → Calls | **Real since Phase 6** — counts from `telephony_calls`; 0 means no calls were placed   |
| Are campaigns running?               | Campaigns                             | Unavailable until Phase 13                                                             |
| What needs attention?                | Health statuses, pending invitations  | Real                                                                                   |
| What happened recently?              | Recent activity                       | Real tenant audit events (safe subset)                                                 |
| How do I start the next task?        | Quick actions                         | Real links for built features; disabled with reason for future ones                    |

**Truthfulness rules (enforced in code and tests):** no sample numbers, no simulated progress, no fake live call rows, no pulsing indicator unless a real check succeeded, no percentage against an undefined base. A dash (—) always means "no data source yet", never zero.

Related: [layout](dashboard-layout.md) · [metric definitions](metric-definitions.md) · [API](dashboard-api.md) · [refresh strategy](dashboard-refresh-strategy.md) · [test plan](../testing/dashboard-test-plan.md).
