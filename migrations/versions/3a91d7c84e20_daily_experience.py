"""add Plan activities and daily reflections

Revision ID: 3a91d7c84e20
Revises: 7e12c4a8f1d0
"""

from alembic import op
import sqlalchemy as sa


revision = "3a91d7c84e20"
down_revision = "7e12c4a8f1d0"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "plan_activities",
        sa.Column("id", sa.Uuid(as_uuid=False), nullable=False),
        sa.Column("owner_id", sa.Uuid(as_uuid=False), nullable=False),
        sa.Column("plan_date", sa.Date(), nullable=False),
        sa.Column("title", sa.String(length=90), nullable=False),
        sa.Column("start_minute", sa.Integer(), nullable=False),
        sa.Column("end_minute", sa.Integer(), nullable=False),
        sa.Column("time_zone", sa.String(length=64), nullable=False),
        sa.Column("note", sa.Text(), server_default="", nullable=False),
        sa.Column("task_id", sa.Uuid(as_uuid=False), nullable=True),
        sa.Column("review", sa.String(length=20), server_default="unreviewed", nullable=False),
        sa.Column("revision", sa.Integer(), server_default="1", nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.CheckConstraint(
            "start_minute >= 0 AND start_minute < 1439",
            name=op.f("ck_plan_activities_start_minute_bounds"),
        ),
        sa.CheckConstraint(
            "end_minute > 0 AND end_minute <= 1439",
            name=op.f("ck_plan_activities_end_minute_bounds"),
        ),
        sa.CheckConstraint(
            "end_minute > start_minute",
            name=op.f("ck_plan_activities_minute_order"),
        ),
        sa.CheckConstraint(
            "review IN ('unreviewed', 'done', 'not-done')",
            name=op.f("ck_plan_activities_review_values"),
        ),
        sa.ForeignKeyConstraint(
            ["owner_id"], ["users.id"],
            name=op.f("fk_plan_activities_owner_id_users"), ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["task_id"], ["tasks.id"],
            name=op.f("fk_plan_activities_task_id_tasks"), ondelete="SET NULL",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_plan_activities")),
    )
    op.create_index("ix_plan_activities_owner_id", "plan_activities", ["owner_id"])
    op.create_index("ix_plan_activities_task_id", "plan_activities", ["task_id"])
    op.create_index(
        "ix_plan_activities_owner_date_start_id",
        "plan_activities",
        ["owner_id", "plan_date", "start_minute", "id"],
    )

    op.create_table(
        "daily_reflections",
        sa.Column("id", sa.Uuid(as_uuid=False), nullable=False),
        sa.Column("owner_id", sa.Uuid(as_uuid=False), nullable=False),
        sa.Column("reflection_date", sa.Date(), nullable=False),
        sa.Column("word", sa.String(length=48), server_default="", nullable=False),
        sa.Column("paragraph", sa.Text(), server_default="", nullable=False),
        sa.Column("person", sa.String(length=120), server_default="", nullable=False),
        sa.Column("curve", sa.JSON(), nullable=False),
        sa.Column("markers", sa.JSON(), nullable=False),
        sa.Column("revision", sa.Integer(), server_default="1", nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(
            ["owner_id"], ["users.id"],
            name=op.f("fk_daily_reflections_owner_id_users"), ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_daily_reflections")),
        sa.UniqueConstraint(
            "owner_id", "reflection_date", name="uq_daily_reflections_owner_date"
        ),
    )
    op.create_index("ix_daily_reflections_owner_id", "daily_reflections", ["owner_id"])


def downgrade() -> None:
    op.drop_index("ix_daily_reflections_owner_id", table_name="daily_reflections")
    op.drop_table("daily_reflections")
    op.drop_index("ix_plan_activities_owner_date_start_id", table_name="plan_activities")
    op.drop_index("ix_plan_activities_task_id", table_name="plan_activities")
    op.drop_index("ix_plan_activities_owner_id", table_name="plan_activities")
    op.drop_table("plan_activities")
