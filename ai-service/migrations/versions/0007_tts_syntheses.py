"""tts_syntheses: texto leído con una voz base de Piper (Paso 18)

Revision ID: 0007
Revises: 0006
Create Date: 2026-12-05
"""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op

revision = "0007"
down_revision = "0006"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "tts_syntheses",
        sa.Column("id", sa.String(length=36), nullable=False),
        sa.Column("job_id", sa.String(length=36), nullable=False),
        sa.Column("engine", sa.String(length=40), nullable=False),
        sa.Column("voice_id", sa.String(length=120), nullable=False),
        sa.Column("text", sa.Text(), nullable=False),
        sa.Column("parameters_json", sa.JSON(), nullable=False),
        sa.Column("output_path", sa.String(length=512), nullable=True),
        sa.Column("duration_seconds", sa.Float(), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(["job_id"], ["jobs.id"], ondelete="RESTRICT"),
        sa.PrimaryKeyConstraint("id"),
    )
    with op.batch_alter_table("tts_syntheses", schema=None) as batch_op:
        batch_op.create_index(batch_op.f("ix_tts_syntheses_job_id"), ["job_id"], unique=False)


def downgrade() -> None:
    with op.batch_alter_table("tts_syntheses", schema=None) as batch_op:
        batch_op.drop_index(batch_op.f("ix_tts_syntheses_job_id"))
    op.drop_table("tts_syntheses")
