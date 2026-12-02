"""Per-user UI preferences: panel order/visibility and sidebar width (customizable shell).

Revision ID: 0025
Revises: 0024
Create Date: 2026-12-02 18:00:00+00:00
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "0025"
down_revision: str | None = "0024"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    # User-scoped (not tenant data), like user_mfa: no RLS. The runtime role gets
    # table privileges through the default privileges set in 0003.
    op.create_table(
        "user_ui_preferences",
        sa.Column("user_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column(
            "preferences",
            postgresql.JSONB(astext_type=sa.Text()),
            server_default=sa.text("'{}'::jsonb"),
            nullable=False,
        ),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.ForeignKeyConstraint(
            ["user_id"],
            ["users.id"],
            name=op.f("fk_user_ui_preferences_user_id_users"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("user_id", name=op.f("pk_user_ui_preferences")),
        sa.CheckConstraint(
            "jsonb_typeof(preferences) = 'object' AND pg_column_size(preferences) <= 16384",
            name=op.f("ck_user_ui_preferences_preferences_shape"),
        ),
    )


def downgrade() -> None:
    op.drop_table("user_ui_preferences")
