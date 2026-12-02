# Database corruption or deletion

- **Contain:** stop writes (scale API and worker to 0) and take a snapshot of what remains.
- **Recover:** follow [backup-dr.md](../backup-dr.md):
  1. Restore the latest verified backup.
  2. Run `alembic upgrade head`.
  3. Reconcile telephony and payments.
- **Validate:**
  - The restore-test checks pass on the recovered database (RLS count, constraints, schema).
  - The tenant isolation smoke test passes.
- **Communicate:** the data-loss window (backup age) to affected workspaces.
- **Review:** compare the measured RPO and RTO against the approved targets.
