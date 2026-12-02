"""training_runs: name, experiment_id y job_id (Paso 15: entrenamiento)

Revision ID: 0004
Revises: 0003
Create Date: 2026-12-02
"""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op

revision = "0004"
down_revision = "0003"
branch_labels = None
depends_on = None


def upgrade() -> None:
    with op.batch_alter_table("training_runs", schema=None) as batch_op:
        batch_op.add_column(sa.Column("name", sa.String(length=120), nullable=True))
        batch_op.add_column(sa.Column("experiment_id", sa.String(length=36), nullable=True))
        batch_op.add_column(sa.Column("job_id", sa.String(length=36), nullable=True))
        batch_op.create_index(batch_op.f("ix_training_runs_experiment_id"), ["experiment_id"], unique=False)
        batch_op.create_index(batch_op.f("ix_training_runs_job_id"), ["job_id"], unique=False)
        batch_op.create_foreign_key(
            "fk_training_runs_experiment_id_experiments", "experiments", ["experiment_id"], ["id"], ondelete="RESTRICT"
        )
        batch_op.create_foreign_key(
            "fk_training_runs_job_id_jobs", "jobs", ["job_id"], ["id"], ondelete="RESTRICT"
        )


def downgrade() -> None:
    with op.batch_alter_table("training_runs", schema=None) as batch_op:
        batch_op.drop_constraint("fk_training_runs_job_id_jobs", type_="foreignkey")
        batch_op.drop_constraint("fk_training_runs_experiment_id_experiments", type_="foreignkey")
        batch_op.drop_index(batch_op.f("ix_training_runs_job_id"))
        batch_op.drop_index(batch_op.f("ix_training_runs_experiment_id"))
        batch_op.drop_column("job_id")
        batch_op.drop_column("experiment_id")
        batch_op.drop_column("name")
