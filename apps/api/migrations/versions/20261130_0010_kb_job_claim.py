"""Phase 9.5: knowledge-base worker job claim (ADR-901).

`kvl_kb_claim_job(lease_seconds)` atomically claims the next runnable ingestion job
across tenants (queued and due, or running with an expired lease = crashed worker),
marks it running with a lease and counts the attempt, and returns only its tenant and
id. The worker then sets that tenant's RLS context for all real work. FOR UPDATE SKIP
LOCKED lets several workers run without taking the same job.

Revision ID: 0010
Revises: 0009
Create Date: 2026-11-30 19:00:00+00:00
"""

from collections.abc import Sequence

from alembic import op

revision: str = "0010"
down_revision: str | None = "0009"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

CLAIM_FN = """
CREATE FUNCTION kvl_kb_claim_job(lease_seconds integer)
  RETURNS TABLE (tenant_id uuid, job_id uuid)
  LANGUAGE sql VOLATILE SECURITY DEFINER SET search_path = public AS
  $$ UPDATE kb_jobs
        SET status = 'running',
            lease_until = now() + make_interval(secs => lease_seconds),
            attempt_count = attempt_count + 1,
            updated_at = now()
      WHERE id = (
            SELECT id FROM kb_jobs
             WHERE (status = 'queued' AND run_after <= now())
                OR (status = 'running' AND lease_until < now())
             ORDER BY run_after, created_at
             LIMIT 1
             FOR UPDATE SKIP LOCKED)
  RETURNING kb_jobs.tenant_id, kb_jobs.id $$;
GRANT EXECUTE ON FUNCTION kvl_kb_claim_job(integer) TO kvl_app;
"""


def upgrade() -> None:
    op.execute(CLAIM_FN)


def downgrade() -> None:
    op.execute("DROP FUNCTION IF EXISTS kvl_kb_claim_job(integer)")
