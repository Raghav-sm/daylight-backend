from __future__ import annotations

from datetime import date, datetime, timezone
from uuid import uuid4

from sqlalchemy import CheckConstraint, Date, DateTime, ForeignKey, Index, Integer, String, Text, Uuid
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.database import Base


class PlanActivity(Base):
    __tablename__ = "plan_activities"
    __table_args__ = (
        CheckConstraint("start_minute >= 0 AND start_minute < 1439", name="start_minute_bounds"),
        CheckConstraint("end_minute > 0 AND end_minute <= 1439", name="end_minute_bounds"),
        CheckConstraint("end_minute > start_minute", name="minute_order"),
        CheckConstraint("review IN ('unreviewed', 'done', 'not-done')", name="review_values"),
        Index("ix_plan_activities_owner_date_start_id", "owner_id", "plan_date", "start_minute", "id"),
    )

    id: Mapped[str] = mapped_column(Uuid(as_uuid=False), primary_key=True, default=lambda: str(uuid4()))
    owner_id: Mapped[str] = mapped_column(
        Uuid(as_uuid=False), ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True
    )
    plan_date: Mapped[date] = mapped_column(Date, nullable=False)
    title: Mapped[str] = mapped_column(String(90), nullable=False)
    start_minute: Mapped[int] = mapped_column(Integer, nullable=False)
    end_minute: Mapped[int] = mapped_column(Integer, nullable=False)
    time_zone: Mapped[str] = mapped_column(String(64), nullable=False)
    note: Mapped[str] = mapped_column(Text, nullable=False, default="", server_default="")
    task_id: Mapped[str | None] = mapped_column(
        Uuid(as_uuid=False), ForeignKey("tasks.id", ondelete="SET NULL"), nullable=True, index=True
    )
    review: Mapped[str] = mapped_column(String(20), nullable=False, default="unreviewed", server_default="unreviewed")
    revision: Mapped[int] = mapped_column(Integer, nullable=False, default=1, server_default="1")
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=lambda: datetime.now(timezone.utc)
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=lambda: datetime.now(timezone.utc),
        onupdate=lambda: datetime.now(timezone.utc),
    )

    owner: Mapped["User"] = relationship(back_populates="plan_activities")
    task: Mapped["Task | None"] = relationship(back_populates="plan_activities")
