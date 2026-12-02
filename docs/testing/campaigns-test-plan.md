# Campaign test plan (Phase 13)

| Area                                                                                                                                     | Automated by                                                             |
| ---------------------------------------------------------------------------------------------------------------------------------------- | ------------------------------------------------------------------------ |
| RBAC (agent role view-only, viewer none, managers cannot approve)                                                                        | `apps/api/tests/test_campaigns.py::test_audience_lifecycle_and_approval` |
| Revision conflict 409; validation blocks without an audience                                                                             | same                                                                     |
| Audience snapshot: consent unknown excluded, DNC, duplicates, no phone, suppression tag, time zone from the number                       | same                                                                     |
| Report: formula-injection guard; marked "no calls placed"; export RBAC                                                                   | same                                                                     |
| Readiness and version freeze; submit with warnings acknowledged; reject needs a reason; approve                                          | same                                                                     |
| Approval invalidation needs confirmation, then records `invalidated`                                                                     | same                                                                     |
| Phase 14 contract; execution unavailable; schedule, pause, resume, cancel, archive; invalid transitions                                  | same                                                                     |
| Activity timeline; schedule preview buckets; immutable versions, records and approvals (trigger); no telephony calls; tenant isolation   | same                                                                     |
| CSV import matched to the CRM (not in CRM, invalid number)                                                                               | `test_self_approval_policy_and_import`                                   |
| Self-approval refused; policy RBAC; platform hour bounds; contact-window block; auto-approval when the policy says so                    | same                                                                     |
| AI campaign: agent required; never-retry and conflicting outcomes blocked                                                                | `test_ai_campaign_readiness_and_templates`                               |
| AI campaign: voice profile required; required fields not captured by the agent; Testing Lab evidence (warn → block); engine-keys warning | same                                                                     |
| Templates strip contact data, apply creates a draft, archived templates cannot be applied; list filters; overview                        | same                                                                     |
| Web: access gate, overview, audience reasons, monitor shows no fake numbers, approval-withdrawal confirmation, permission-gated actions  | `apps/web/tests/campaigns.test.tsx`                                      |
| E2E (desktop/tablet/mobile + axe): create → goals → knobs → CRM snapshot → validation blocks without consent → execution unavailable     | `apps/web/e2e/campaigns.spec.ts`                                         |
