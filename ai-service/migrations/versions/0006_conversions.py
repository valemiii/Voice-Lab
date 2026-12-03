"""conversions: original_name, device y voice_model_id opcional (Paso 10: conversión)

Revision ID: 0006
Revises: 0005
Create Date: 2026-12-02
"""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op

revision = "0006"
down_revision = "0005"
branch_labels = None
depends_on = None

# La clave foránea de 0001 no tiene nombre: se le da uno al reflejarla para poder cambiarla.
NAMING = {"fk": "fk_%(table_name)s_%(column_0_name)s_%(referred_table_name)s"}
FK_MODEL = "fk_conversions_voice_model_id_voice_models"


def upgrade() -> None:
    with op.batch_alter_table("conversions", schema=None, naming_convention=NAMING) as batch_op:
        batch_op.add_column(sa.Column("original_name", sa.String(length=255), nullable=True))
        batch_op.add_column(sa.Column("device", sa.String(length=20), nullable=True))
        batch_op.alter_column("voice_model_id", existing_type=sa.String(length=36), nullable=True)
        batch_op.drop_constraint(FK_MODEL, type_="foreignkey")
        batch_op.create_foreign_key(FK_MODEL, "voice_models", ["voice_model_id"], ["id"], ondelete="SET NULL")


def downgrade() -> None:
    with op.batch_alter_table("conversions", schema=None, naming_convention=NAMING) as batch_op:
        batch_op.drop_constraint(FK_MODEL, type_="foreignkey")
        batch_op.create_foreign_key(FK_MODEL, "voice_models", ["voice_model_id"], ["id"], ondelete="RESTRICT")
        batch_op.alter_column("voice_model_id", existing_type=sa.String(length=36), nullable=False)
        batch_op.drop_column("device")
        batch_op.drop_column("original_name")
