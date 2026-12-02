# App Shell

| Part                     | Behaviour                                                                                                                                                                                                                               |
| ------------------------ | --------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| **Top bar**              | Brand · workspace switcher (tablet) · section links (xl) · notifications (disabled — no notification system yet, never a fake count) · **Help** dialog · user menu (account security, security events if platform permission, sign out) |
| **Sidebar** (≥ lg)       | Workspace switcher · all modules in roadmap order with phase tags (`P5`…, `TBD`) for planned ones · API status card · **Collapse** toggle                                                                                               |
| **Collapsed sidebar**    | 4.25 rem icon rail; links keep their accessible names (`aria-label`, including "planned, Phase N"); hover/focus tooltip; compact switcher and API LED. Remembered per browser (`localStorage`, convenience only)                        |
| **Mobile/tablet** (< lg) | Sidebar becomes a drawer (native `<dialog>`, focus-trapped, Esc closes) containing switcher, modules and account links                                                                                                                  |
| **Active state**         | `aria-current="page"` on the module whose route (or sub-route) is open                                                                                                                                                                  |
| **Permission-aware**     | Account links depend on platform permissions; workspace pages and settings tabs on workspace permissions. Server enforcement is independent of what the shell shows                                                                     |
| **Help**                 | Getting started, what "P5 / —" mean, how to report a problem with a request ID, keyboard basics, build version                                                                                                                          |

Keyboard: skip link → main; Tab order follows visual order; menus and dialogs close with Escape; tabs use arrow keys.
