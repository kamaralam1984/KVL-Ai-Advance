# Release process

1. **CI must pass on the exact commit.** Its jobs are:
   - lint, format and types (`mypy --strict`)
   - API and web tests
   - migration up/down/up
   - pip-audit and pnpm audit
   - gitleaks
   - E2E across 3 viewports with axe
   - supply chain: images, SPDX SBOMs and a Trivy scan that fails on CRITICAL
2. In **/operations → Releases**, record the release: version, commit SHA, environment and the image digests from the CI artifact `release-evidence-<sha>`. The current migration head is captured automatically.
3. **Staging first.** Run smoke and E2E against it, then mark the release deployed.
4. **Production go/no-go.** The six roles each record approve or reject with a note on the evidence they reviewed: engineering, security, product, operations, privacy and executive. Marking a production release _deployed_ is refused until all six approve and none reject.
5. Before deploying:
   1. Take a backup with `backup.sh`.
   2. Run the reviewed migrations.
   3. Deploy the API, worker and web.
   4. Run the health checks and smoke tests.
6. Roll out to internal users, then a small tenant cohort, then wider. Watch the console between each step.
7. **Stop or roll back** if any of these happens:
   - cross-tenant exposure, or an auth bypass
   - a consent or opt-out failure, or duplicate calls or charges
   - a sustained outage
   - critical data corruption

   Never blindly reverse an irreversible migration; ship a reviewed forward fix instead.

**Repository controls (owner action, finding `branch-protection`):**

- Protect `main`: require a pull request, one independent review and a passing CI, and forbid force-pushes.
- Restrict who can deploy.
