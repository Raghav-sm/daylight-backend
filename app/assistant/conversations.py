from datetime import datetime, timezone

from fastapi import HTTPException
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError, OperationalError
from sqlalchemy.orm import Session, selectinload

from app.models import AssistantActionApproval, AssistantConversation, AssistantMessage
from app.schemas.assistant import AssistantActionApprovalRead, AssistantConversationRead, AssistantConversationSummary


def list_conversations(db: Session, owner_id: str) -> list[AssistantConversationSummary]:
    rows = db.scalars(
        select(AssistantConversation)
        .where(AssistantConversation.owner_id == owner_id)
        .order_by(AssistantConversation.updated_at.desc())
        .limit(50)
    ).all()
    return [AssistantConversationSummary.model_validate(row) for row in rows]


def get_conversation(db: Session, conversation_id: str, owner_id: str) -> AssistantConversation:
    conversation = db.scalar(
        select(AssistantConversation)
        .options(selectinload(AssistantConversation.messages))
        .options(selectinload(AssistantConversation.approvals))
        .where(
            AssistantConversation.id == conversation_id,
            AssistantConversation.owner_id == owner_id,
        )
    )
    if conversation is None:
        raise HTTPException(status_code=404, detail="Conversation not found")
    return conversation


def conversation_read(conversation: AssistantConversation) -> AssistantConversationRead:
    return AssistantConversationRead(
        id=conversation.id,
        title=conversation.title,
        model_id=conversation.model_id,
        effort=conversation.effort,
        created_at=conversation.created_at,
        updated_at=conversation.updated_at,
        messages=conversation.messages,
        approvals=[
            AssistantActionApprovalRead(
                id=approval.id,
                proposal_message_id=approval.proposal_message_id,
                status="expired" if approval.status == "pending" and _utc(approval.expires_at) <= datetime.now(timezone.utc) else approval.status,
                expires_at=approval.expires_at,
                preview=approval.preview,
            )
            for approval in conversation.approvals
        ],
    )


def save_exchange(
    db: Session,
    *,
    owner_id: str,
    conversation: AssistantConversation | None,
    message: str,
    answer: str,
    model_id: str,
    effort: str,
    project_id: str | None,
    project_name: str | None,
    graph_state: list[dict],
    activities: list[dict] | None = None,
    proposal: dict | None = None,
) -> AssistantConversation:
    now = datetime.now(timezone.utc)
    if conversation is None:
        conversation = AssistantConversation(
            owner_id=owner_id,
            title=message.strip().replace("\n", " ")[:120] or "New conversation",
            model_id=model_id,
            effort=effort,
            graph_state=graph_state,
            graph_state_model_id=model_id,
            created_at=now,
            updated_at=now,
        )
        db.add(conversation)
        db.flush()
        current_position = 0
    else:
        current_position = max((item.position for item in conversation.messages), default=-1) + 1
        conversation.model_id = model_id
        conversation.effort = effort
        conversation.updated_at = now
        conversation.graph_state = graph_state
        conversation.graph_state_model_id = model_id

    messages = [
            AssistantMessage(
                role="user",
                content=message,
                project_id=project_id,
                project_name=project_name,
                position=current_position,
                created_at=now,
            ),
            AssistantMessage(
                role="assistant",
                content=answer,
                model_id=model_id,
                effort=effort,
                activities=activities or [],
                position=current_position + 1,
                created_at=now,
            ),
        ]
    conversation.messages.extend(messages)
    if proposal is not None:
        db.flush()
        db.add(AssistantActionApproval(
            conversation_id=conversation.id,
            proposal_message_id=messages[1].id,
            tool_name=proposal["tool_name"],
            arguments=proposal["arguments"],
            snapshot=proposal["snapshot"],
            preview=proposal["preview"],
            status="pending",
            created_at=now,
            expires_at=_utc(proposal["expires_at"]),
        ))
    try:
        db.commit()
    except (IntegrityError, OperationalError) as error:
        db.rollback()
        if proposal is not None:
            raise HTTPException(
                status_code=409,
                detail="This conversation changed while the action was being prepared. Reload it before trying again.",
            ) from error
        raise
    return get_conversation(db, conversation.id, owner_id)


def _utc(value: datetime) -> datetime:
    return value.replace(tzinfo=timezone.utc) if value.tzinfo is None else value


def append_approval_receipt(
    db: Session,
    conversation: AssistantConversation,
    *,
    approval: AssistantActionApproval,
    decision: str,
    receipt: str,
) -> None:
    now = datetime.now(timezone.utc)
    position = max((item.position for item in conversation.messages), default=-1) + 1
    user_content = "Confirmed the proposed action." if decision == "approve" else "Cancelled the proposed action."
    activity_status = {
        "applied": "completed",
        "cancelled": "cancelled",
        "expired": "expired",
        "stale": "stale",
    }.get(approval.status, "failed")
    proposal_message = next(
        (item for item in conversation.messages if item.id == approval.proposal_message_id),
        None,
    )
    if proposal_message is not None:
        proposal_message.activities = [
            {
                **activity,
                "status": activity_status,
                "output": receipt,
            }
            if activity.get("status") == "awaiting_approval"
            else activity
            for activity in proposal_message.activities
        ]
    conversation.messages.extend([
        AssistantMessage(role="user", content=user_content, position=position, created_at=now),
        AssistantMessage(
            role="assistant", content=receipt, position=position + 1, created_at=now
        ),
    ])
    conversation.updated_at = now
    if conversation.graph_state:
        try:
            from langchain_core.messages import AIMessage, HumanMessage, message_to_dict

            conversation.graph_state = [
                *conversation.graph_state,
                message_to_dict(HumanMessage(content=user_content)),
                message_to_dict(AIMessage(content=receipt)),
            ]
        except ImportError:
            conversation.graph_state = None
            conversation.graph_state_model_id = None
    db.flush()
