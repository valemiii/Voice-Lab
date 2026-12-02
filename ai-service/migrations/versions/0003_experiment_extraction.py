"""experiments.extract_job_id (Paso 14: extracción de características)

Revision ID: 0003
Revises: 0002
Create Date: 2026-12-01
"""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op

revision = "0003"
down_revision = "0002"
branch_labels = None
depends_on = None


def upgrade() -> None:
    with op.batch_alter_table("experiments", schema=None) as batch_op:
        batch_op.add_column(sa.Column("extract_job_id", sa.String(length=36), nullable=True))
        batch_op.create_index(batch_op.f("ix_experiments_extract_job_id"), ["extract_job_id"], unique=False)
        batch_op.create_foreign_key(
            "fk_experiments_extract_job_id_jobs", "jobs", ["extract_job_id"], ["id"], ondelete="RESTRICT"
        )


def downgrade() -> None:
    with op.batch_alter_table("experiments", schema=None) as batch_op:
        batch_op.drop_constraint("fk_experiments_extract_job_id_jobs", type_="foreignkey")
        batch_op.drop_index(batch_op.f("ix_experiments_extract_job_id"))
        batch_op.drop_column("extract_job_id")
