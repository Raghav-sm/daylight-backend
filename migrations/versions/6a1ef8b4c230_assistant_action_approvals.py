"""Persist Daylight assistant action approvals.

Revision ID: 6a1ef8b4c230
Revises: 5e32c8af94b1
"""

from alembic import op
import sqlalchemy as sa

revision = "6a1ef8b4c230"
down_revision = "5e32c8af94b1"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "assistant_action_approvals",
        sa.Column("id", sa.Uuid(as_uuid=False), nullable=False),
        sa.Column("conversation_id", sa.Uuid(as_uuid=False), nullable=False),
        sa.Column("proposal_message_id", sa.Uuid(as_uuid=False), nullable=False),
        sa.Column("tool_name", sa.String(length=64), nullable=False),
        sa.Column("arguments", sa.JSON(), nullable=False),
        sa.Column("snapshot", sa.JSON(), nullable=False),
        sa.Column("preview", sa.JSON(), nullable=False),
        sa.Column("status", sa.String(length=16), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("resolved_at", sa.DateTime(timezone=True), nullable=True),
        sa.ForeignKeyConstraint(["conversation_id"], ["assistant_conversations.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["proposal_message_id"], ["assistant_messages.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("proposal_message_id"),
    )
    op.create_index("ix_assistant_action_approvals_conversation_id", "assistant_action_approvals", ["conversation_id"])
    op.create_index("ix_assistant_action_approvals_status", "assistant_action_approvals", ["status"])
    op.create_index("ix_assistant_action_approvals_expires_at", "assistant_action_approvals", ["expires_at"])
    op.create_index(
        "uq_assistant_action_approvals_pending_conversation",
        "assistant_action_approvals",
        ["conversation_id"],
        unique=True,
        sqlite_where=sa.text("status = 'pending'"),
        postgresql_where=sa.text("status = 'pending'"),
    )


def downgrade() -> None:
    op.drop_index("uq_assistant_action_approvals_pending_conversation", table_name="assistant_action_approvals")
    op.drop_index("ix_assistant_action_approvals_expires_at", table_name="assistant_action_approvals")
    op.drop_index("ix_assistant_action_approvals_status", table_name="assistant_action_approvals")
    op.drop_index("ix_assistant_action_approvals_conversation_id", table_name="assistant_action_approvals")
    op.drop_table("assistant_action_approvals")
