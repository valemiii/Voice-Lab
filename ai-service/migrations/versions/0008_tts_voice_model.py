"""tts_syntheses.voice_model_id: texto leído y convertido con un modelo (Paso 19)

Revision ID: 0008
Revises: 0007
Create Date: 2026-12-06
"""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op

revision = "0008"
down_revision = "0007"
branch_labels = None
depends_on = None

FK_MODEL = "fk_tts_syntheses_voice_model_id_voice_models"


def upgrade() -> None:
    with op.batch_alter_table("tts_syntheses", schema=None) as batch_op:
        batch_op.add_column(sa.Column("voice_model_id", sa.String(length=36), nullable=True))
        batch_op.create_index(batch_op.f("ix_tts_syntheses_voice_model_id"), ["voice_model_id"], unique=False)
        batch_op.create_foreign_key(FK_MODEL, "voice_models", ["voice_model_id"], ["id"], ondelete="SET NULL")


def downgrade() -> None:
    with op.batch_alter_table("tts_syntheses", schema=None) as batch_op:
        batch_op.drop_constraint(FK_MODEL, type_="foreignkey")
        batch_op.drop_index(batch_op.f("ix_tts_syntheses_voice_model_id"))
        batch_op.drop_column("voice_model_id")
