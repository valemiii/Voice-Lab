"""voice_models: training_run_id y job_id (Paso 16: exportar modelos)

Revision ID: 0005
Revises: 0004
Create Date: 2026-12-02
"""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op

revision = "0005"
down_revision = "0004"
branch_labels = None
depends_on = None


def upgrade() -> None:
    with op.batch_alter_table("voice_models", schema=None) as batch_op:
        batch_op.add_column(sa.Column("training_run_id", sa.String(length=36), nullable=True))
        batch_op.add_column(sa.Column("job_id", sa.String(length=36), nullable=True))
        batch_op.create_index(batch_op.f("ix_voice_models_training_run_id"), ["training_run_id"], unique=False)
        batch_op.create_index(batch_op.f("ix_voice_models_job_id"), ["job_id"], unique=False)
        batch_op.create_foreign_key(
            "fk_voice_models_training_run_id_training_runs",
            "training_runs",
            ["training_run_id"],
            ["id"],
            ondelete="RESTRICT",
        )
        batch_op.create_foreign_key("fk_voice_models_job_id_jobs", "jobs", ["job_id"], ["id"], ondelete="RESTRICT")


def downgrade() -> None:
    with op.batch_alter_table("voice_models", schema=None) as batch_op:
        batch_op.drop_constraint("fk_voice_models_job_id_jobs", type_="foreignkey")
        batch_op.drop_constraint("fk_voice_models_training_run_id_training_runs", type_="foreignkey")
        batch_op.drop_index(batch_op.f("ix_voice_models_job_id"))
        batch_op.drop_index(batch_op.f("ix_voice_models_training_run_id"))
        batch_op.drop_column("job_id")
        batch_op.drop_column("training_run_id")
