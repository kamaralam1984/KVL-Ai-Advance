# Telephony or AI provider outage

- **Detect:** failed-call spike, circuit breaker open, AI job failures (console metrics), provider status page.
- **Contain:**
  - The circuit breakers pause calls automatically.
  - Pause running campaigns (Execution → Pause) so attempts are not burned.
  - Calls stuck in `unknown` state are reconciled with the provider, never retried blindly.
- **Communicate:** status update to affected workspaces.
- **Recover and validate:**
  1. Run a provider re-test in Telephony.
  2. Resume campaigns.
  3. Check the stuck-call metric returns to 0.
- **Review:** provider SLA, fallback options.
