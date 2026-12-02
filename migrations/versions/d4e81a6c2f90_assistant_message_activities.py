"""store public assistant tool activity with each message

Revision ID: d4e81a6c2f90
Revises: 6a1ef8b4c230
"""

from alembic import op
import sqlalchemy as sa


revision = "d4e81a6c2f90"
down_revision = "6a1ef8b4c230"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column(
        "assistant_messages",
        sa.Column("activities", sa.JSON(), nullable=False, server_default=sa.text("'[]'")),
    )


def downgrade() -> None:
    op.drop_column("assistant_messages", "activities")
