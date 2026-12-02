from __future__ import annotations

from datetime import date, datetime, timezone
from uuid import uuid4

from sqlalchemy import Date, DateTime, ForeignKey, Integer, JSON, String, Text, UniqueConstraint, Uuid
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.database import Base


class DailyReflection(Base):
    __tablename__ = "daily_reflections"
    __table_args__ = (UniqueConstraint("owner_id", "reflection_date", name="uq_daily_reflections_owner_date"),)

    id: Mapped[str] = mapped_column(Uuid(as_uuid=False), primary_key=True, default=lambda: str(uuid4()))
    owner_id: Mapped[str] = mapped_column(
        Uuid(as_uuid=False), ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True
    )
    reflection_date: Mapped[date] = mapped_column(Date, nullable=False)
    word: Mapped[str] = mapped_column(String(48), nullable=False, default="", server_default="")
    paragraph: Mapped[str] = mapped_column(Text, nullable=False, default="", server_default="")
    person: Mapped[str] = mapped_column(String(120), nullable=False, default="", server_default="")
    curve: Mapped[list[dict[str, float]]] = mapped_column(JSON, nullable=False, default=list)
    markers: Mapped[list[dict[str, str | float]]] = mapped_column(JSON, nullable=False, default=list)
    revision: Mapped[int] = mapped_column(Integer, nullable=False, default=1, server_default="1")
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=lambda: datetime.now(timezone.utc)
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=lambda: datetime.now(timezone.utc),
        onupdate=lambda: datetime.now(timezone.utc),
    )

    owner: Mapped["User"] = relationship(back_populates="daily_reflections")
