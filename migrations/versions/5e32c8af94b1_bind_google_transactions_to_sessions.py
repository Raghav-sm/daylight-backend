"""Bind Google account changes to the initiating session.

Revision ID: 5e32c8af94b1
Revises: 3a91d7c84e20
"""

from alembic import op
import sqlalchemy as sa

revision = "5e32c8af94b1"
down_revision = "3a91d7c84e20"
branch_labels = None
depends_on = None


def upgrade() -> None:
    with op.batch_alter_table("google_login_transactions") as batch:
        batch.add_column(sa.Column("auth_session_id", sa.Uuid(as_uuid=False), nullable=True))
        batch.create_foreign_key(
            "fk_google_login_transactions_auth_session_id_auth_sessions",
            "auth_sessions",
            ["auth_session_id"],
            ["id"],
            ondelete="CASCADE",
        )
        batch.create_index("ix_google_login_transactions_auth_session_id", ["auth_session_id"])


def downgrade() -> None:
    with op.batch_alter_table("google_login_transactions") as batch:
        batch.drop_index("ix_google_login_transactions_auth_session_id")
        batch.drop_constraint("fk_google_login_transactions_auth_session_id_auth_sessions", type_="foreignkey")
        batch.drop_column("auth_session_id")
