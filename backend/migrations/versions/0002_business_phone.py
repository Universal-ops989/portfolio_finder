"""add business phone

Revision ID: 0002
Revises: 0001
Create Date: 2026-12-04
"""
from alembic import op
import sqlalchemy as sa

revision = "0002"
down_revision = "0001"
branch_labels = None
depends_on = None


def upgrade() -> None:
    with op.batch_alter_table("portfolios") as batch:
        batch.add_column(sa.Column("business_phone", sa.String(length=40), nullable=True))


def downgrade() -> None:
    with op.batch_alter_table("portfolios") as batch:
        batch.drop_column("business_phone")
