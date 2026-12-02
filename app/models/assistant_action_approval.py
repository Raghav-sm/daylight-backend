from __future__ import annotations

from datetime import datetime
from uuid import uuid4

from sqlalchemy import DateTime, ForeignKey, Index, JSON, String, Uuid, text
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.database import Base


class AssistantActionApproval(Base):
    __tablename__ = "assistant_action_approvals"
    __table_args__ = (
        Index(
            "uq_assistant_action_approvals_pending_conversation",
            "conversation_id",
            unique=True,
            sqlite_where=text("status = 'pending'"),
            postgresql_where=text("status = 'pending'"),
        ),
    )

    id: Mapped[str] = mapped_column(Uuid(as_uuid=False), primary_key=True, default=lambda: str(uuid4()))
    conversation_id: Mapped[str] = mapped_column(
        Uuid(as_uuid=False), ForeignKey("assistant_conversations.id", ondelete="CASCADE"), nullable=False, index=True
    )
    proposal_message_id: Mapped[str] = mapped_column(
        Uuid(as_uuid=False), ForeignKey("assistant_messages.id", ondelete="CASCADE"), nullable=False, unique=True
    )
    tool_name: Mapped[str] = mapped_column(String(64), nullable=False)
    arguments: Mapped[dict] = mapped_column(JSON, nullable=False)
    snapshot: Mapped[dict] = mapped_column(JSON, nullable=False)
    preview: Mapped[dict] = mapped_column(JSON, nullable=False)
    status: Mapped[str] = mapped_column(String(16), nullable=False, default="pending", index=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, index=True)
    resolved_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)

    conversation: Mapped["AssistantConversation"] = relationship(back_populates="approvals")
    proposal_message: Mapped["AssistantMessage"] = relationship()
