"""Phase 1 foundation: app_metadata table.

Revision ID: 0001
Revises:
Create Date: 2026-11-29

Reversible. Downgrade drops app_metadata (contains only non-secret metadata).
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "0001"
down_revision: str | None = None
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "app_metadata",
        sa.Column(
            "id",
            postgresql.UUID(as_uuid=True),
            server_default=sa.text("gen_random_uuid()"),
            nullable=False,
        ),
        sa.Column("key", sa.String(length=128), nullable=False),
        sa.Column("value", postgresql.JSONB(), nullable=False),
        sa.Column(
            "created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False
        ),
        sa.Column(
            "updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False
        ),
        sa.PrimaryKeyConstraint("id", name="pk_app_metadata"),
        sa.UniqueConstraint("key", name="uq_app_metadata_key"),
    )
    op.execute(
        """
        INSERT INTO app_metadata (key, value)
        VALUES ('schema_foundation', '{"phase": 1, "description": "KVL AI CALL foundation schema"}')
        """
    )


def downgrade() -> None:
    op.drop_table("app_metadata")
