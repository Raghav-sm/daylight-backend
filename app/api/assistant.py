import logging
import json
import time
from datetime import datetime, timezone

from fastapi import APIRouter, Depends, HTTPException, status
from fastapi.responses import StreamingResponse
from sqlalchemy import select, update
from sqlalchemy.orm import Session

from app.assistant.approval_actions import execute_action
from app.assistant.conversations import (
    append_approval_receipt,
    conversation_read,
    get_conversation,
    list_conversations,
    save_exchange,
)
from app.assistant.model_catalog import get_model_catalog
from app.database import get_db
from app.models import AssistantActionApproval, AuthSession, User
from app.schemas.assistant import (
    AssistantApprovalDecision,
    AssistantChatRequest,
    AssistantConversationRead,
    AssistantConversationSummary,
    AssistantModelCatalog,
)
from app.security.dependencies import get_current_user, require_csrf
from app.services import project_service

logger = logging.getLogger(__name__)
router = APIRouter(prefix="/assistant", tags=["assistant"])


def _assistant_event_stream(data: dict) -> str:
    return f"data: {json.dumps(data, ensure_ascii=False, default=str)}\n\n"


@router.get("/models", response_model=AssistantModelCatalog)
def get_models(_user: User = Depends(get_current_user)) -> AssistantModelCatalog:
    """Return configured model choices without returning provider credentials."""
    return get_model_catalog()


@router.get("/conversations", response_model=list[AssistantConversationSummary])
def get_conversations(
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> list[AssistantConversationSummary]:
    return list_conversations(db, user.id)


@router.get("/conversations/{conversation_id}", response_model=AssistantConversationRead)
def get_conversation_detail(
    conversation_id: str,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> AssistantConversationRead:
    return conversation_read(get_conversation(db, conversation_id, user.id))


@router.post("/chat")
async def chat(
    request: AssistantChatRequest,
    user: User = Depends(get_current_user),
    _csrf: AuthSession = Depends(require_csrf),
    db: Session = Depends(get_db),
) -> StreamingResponse:
    catalog = get_model_catalog()
    model = next((item for item in catalog.models if item.id == request.model_id), None)
    if model is None or not model.available:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="That model is not configured.")
    if request.effort not in model.supported_efforts:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail="That reasoning effort is not supported by the selected model.",
        )

    conversation = None
    history = []
    try:
        from langchain_core.messages import AIMessage, HumanMessage, messages_from_dict

        from app.assistant.graph import stream_agent
    except ImportError as error:
        logger.exception("Assistant runtime dependencies are not installed")
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Install the backend assistant dependencies before using chat.",
        ) from error

    if request.conversation_id:
        conversation = get_conversation(db, request.conversation_id, user.id)
        pending_approval = next(
            (row for row in conversation.approvals if row.status == "pending"),
            None,
        )
        if pending_approval and _utc(pending_approval.expires_at) > datetime.now(timezone.utc):
            raise HTTPException(status_code=409, detail="Confirm or cancel the pending action before sending another message in this conversation.")
        if pending_approval:
            now = datetime.now(timezone.utc)
            expired = db.execute(
                update(AssistantActionApproval)
                .where(
                    AssistantActionApproval.id == pending_approval.id,
                    AssistantActionApproval.conversation_id == conversation.id,
                    AssistantActionApproval.status == "pending",
                    AssistantActionApproval.expires_at <= now,
                )
                .values(status="expired", resolved_at=now)
                .execution_options(synchronize_session=False)
            )
            if expired.rowcount == 1:
                pending_approval.status = "expired"
                pending_approval.resolved_at = now
                append_approval_receipt(
                    db,
                    conversation,
                    approval=pending_approval,
                    decision="cancel",
                    receipt="This approval expired before it was confirmed. Ask me again to prepare a new action.",
                )
                db.commit()
            else:
                db.rollback()
                conversation = get_conversation(db, request.conversation_id, user.id)
                active_approval = next(
                    (row for row in conversation.approvals if row.status == "pending"),
                    None,
                )
                if active_approval and _utc(active_approval.expires_at) > datetime.now(timezone.utc):
                    raise HTTPException(status_code=409, detail="Confirm or cancel the pending action before sending another message in this conversation.")
        if conversation.graph_state and conversation.graph_state_model_id == request.model_id:
            history = messages_from_dict(conversation.graph_state)
        else:
            for saved in conversation.messages:
                if saved.role == "user":
                    content = saved.content
                    if saved.project_name:
                        content = f"[Selected project context: {saved.project_name}]\n{content}"
                    history.append(HumanMessage(content=content))
                elif saved.role == "assistant":
                    history.append(AIMessage(content=saved.content))

    project_name = None
    selected_project = None
    if request.project_id:
        project = project_service.get_project(db, request.project_id, user.id)
        project_name = project.name
        selected_project = f"{project.name} (project id {project.id})"

    current_message = request.message.strip()
    graph_message = current_message
    if selected_project:
        graph_message = f"[Selected project context: {selected_project}]\n{current_message}"
    history.append(HumanMessage(content=graph_message))

    async def stream_response():
        started_at = time.monotonic()
        yield _assistant_event_stream({
            "type": "reasoning",
            "status": "running",
            "title": "Thinking",
        })

        try:
            result = None
            async for event in stream_agent(
                owner_id=user.id,
                model_id=request.model_id,
                effort=request.effort,
                messages=history,
            ):
                if event["type"] == "agent.result":
                    result = event["result"]
                    break
                if event["type"] == "activity":
                    from app.schemas.assistant import AssistantToolActivity

                    event["activity"] = AssistantToolActivity.model_validate(
                        event["activity"]
                    ).model_dump(mode="json", by_alias=True)
                yield _assistant_event_stream(event)

            if result is None or not result.get("answer"):
                yield _assistant_event_stream({
                    "type": "turn.failed",
                    "message": "The assistant returned an empty response. Your conversation was not saved.",
                })
                return

            saved_conversation = save_exchange(
                db,
                owner_id=user.id,
                conversation=conversation,
                message=current_message,
                answer=result["answer"],
                model_id=request.model_id,
                effort=request.effort,
                project_id=request.project_id,
                project_name=project_name,
                graph_state=result["graph_state"],
                activities=result.get("activities", []),
                proposal=result.get("proposal"),
            )
            completed = conversation_read(saved_conversation)
            activity_count = len(result.get("activities", []))
            summary = (
                f"Used {activity_count} Daylight tool step(s) to prepare the response."
                if activity_count
                else "Answered directly without running a Daylight tool."
            )
            yield _assistant_event_stream({
                "type": "reasoning",
                "status": "completed",
                "title": "Thought",
                "durationMs": round((time.monotonic() - started_at) * 1000),
                "summary": summary,
            })
            yield _assistant_event_stream({
                "type": "turn.completed",
                "conversation": completed.model_dump(mode="json", by_alias=True),
            })
        except Exception as error:
            logger.exception("Daylight assistant turn failed for user %s", user.id)
            message = str(error)
            safe_message = (
                message
                if "not configured" in message.lower()
                else "The assistant could not complete this message. Your conversation was not saved."
            )
            yield _assistant_event_stream({"type": "turn.failed", "message": safe_message})

    return StreamingResponse(
        stream_response(),
        media_type="text/event-stream",
        headers={
            "Cache-Control": "no-cache, no-transform",
            "X-Accel-Buffering": "no",
        },
    )


@router.post(
    "/conversations/{conversation_id}/approvals/{approval_id}/decision",
    response_model=AssistantConversationRead,
)
def decide_approval(
    conversation_id: str,
    approval_id: str,
    decision: AssistantApprovalDecision,
    user: User = Depends(get_current_user),
    _csrf: AuthSession = Depends(require_csrf),
    db: Session = Depends(get_db),
) -> AssistantConversationRead:
    conversation = get_conversation(db, conversation_id, user.id)
    approval = db.scalar(
        select(AssistantActionApproval)
        .where(
            AssistantActionApproval.id == approval_id,
            AssistantActionApproval.conversation_id == conversation.id,
        )
        .with_for_update()
    )
    if approval is None:
        raise HTTPException(status_code=404, detail="Approval not found")
    if approval.status != "pending":
        return conversation_read(conversation)

    now = datetime.now(timezone.utc)
    if _utc(approval.expires_at) <= now:
        approval.status = "expired"
        approval.resolved_at = now
        append_approval_receipt(
            db,
            conversation,
            approval=approval,
            decision="cancel",
            receipt="This approval expired before it was confirmed. Ask me again to prepare a new action.",
        )
        db.commit()
        return conversation_read(get_conversation(db, conversation.id, user.id))

    target_status = "applied" if decision.decision == "approve" else "cancelled"
    claimed = db.execute(
        update(AssistantActionApproval)
        .where(
            AssistantActionApproval.id == approval.id,
            AssistantActionApproval.conversation_id == conversation.id,
            AssistantActionApproval.status == "pending",
            AssistantActionApproval.expires_at > now,
        )
        .values(status=target_status, resolved_at=now)
        .execution_options(synchronize_session=False)
    )
    if claimed.rowcount != 1:
        db.rollback()
        return conversation_read(get_conversation(db, conversation_id, user.id))
    approval.status = target_status
    approval.resolved_at = now

    if decision.decision == "cancel":
        append_approval_receipt(
            db, conversation, approval=approval, decision="cancel",
            receipt="I cancelled the action. No changes were made.",
        )
        db.commit()
        return conversation_read(get_conversation(db, conversation.id, user.id))

    try:
        with db.begin_nested():
            result = execute_action(db, user.id, {
                "tool_name": approval.tool_name,
                "arguments": approval.arguments,
                "snapshot": approval.snapshot,
                "preview": approval.preview,
            })
            db.flush()
        receipt = "The action was completed. " + _format_action_result(result)
    except HTTPException as error:
        approval.status = "stale"
        receipt = f"I couldn't apply that action because its preview is no longer current. {error.detail} Please ask me to prepare it again."

    append_approval_receipt(
        db, conversation, approval=approval, decision="approve", receipt=receipt,
    )
    db.commit()
    return conversation_read(get_conversation(db, conversation.id, user.id))


def _format_action_result(result: dict | list[dict]) -> str:
    if isinstance(result, list):
        return f"Updated {len(result)} items."
    return result.get("message") or result.get("title") or "The requested change is now in Daylight."


def _utc(value: datetime) -> datetime:
    return value.replace(tzinfo=timezone.utc) if value.tzinfo is None else value
