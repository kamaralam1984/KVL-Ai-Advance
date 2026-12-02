"""Phase 8.7: AI voice calls. Adds the `ai_voice` call channel (the answered call is
bridged into the voice engine's media stream) and `voice_sessions.runtime_config`
(instructions, voice, language and model choices the engine loads at stream time;
never credentials).

Hand-written: Alembic does not autogenerate CHECK constraint changes.

Revision ID: 0008
Revises: 0007
Create Date: 2026-11-30 18:00:00+00:00
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "0008"
down_revision: str | None = "0007"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

OLD = "channel IN ('provider_message', 'phone_bridge', 'softphone')"
NEW = "channel IN ('provider_message', 'phone_bridge', 'softphone', 'ai_voice')"


def upgrade() -> None:
    op.drop_constraint(op.f("ck_telephony_calls_channel_valid"), "telephony_calls", type_="check")
    op.create_check_constraint(op.f("ck_telephony_calls_channel_valid"), "telephony_calls", NEW)
    op.add_column(
        "voice_sessions",
        sa.Column(
            "runtime_config",
            postgresql.JSONB(astext_type=sa.Text()),
            server_default=sa.text("'{}'::jsonb"),
            nullable=False,
        ),
    )


def downgrade() -> None:
    op.drop_column("voice_sessions", "runtime_config")
    # AI calls cannot satisfy the old constraint: relabel them as provider messages.
    op.execute("UPDATE telephony_calls SET channel = 'provider_message' WHERE channel = 'ai_voice'")
    op.drop_constraint(op.f("ck_telephony_calls_channel_valid"), "telephony_calls", type_="check")
    op.create_check_constraint(op.f("ck_telephony_calls_channel_valid"), "telephony_calls", OLD)
