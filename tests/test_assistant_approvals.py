from datetime import datetime, timedelta, timezone
from uuid import uuid4

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.assistant.approval_actions import prepare_action
from app.assistant.conversations import save_exchange
from app.models import AssistantActionApproval, AssistantConversation, AssistantMessage, Task, User


def _create_pending_approval(db_engine, project_id: str, tool_name: str, arguments: dict, *, expired=False):
    with Session(db_engine, expire_on_commit=False) as db:
        owner = db.scalar(select(User).where(User.email == "test@example.com"))
        prepared = prepare_action(db, owner.id, tool_name, arguments)
        if expired:
            prepared["expires_at"] = datetime.now(timezone.utc) - timedelta(minutes=1)
        conversation = save_exchange(
            db,
            owner_id=owner.id,
            conversation=None,
            message="Please prepare that change.",
            answer="This action is ready for your review.",
            model_id="test-model",
            effort="medium",
            project_id=None,
            project_name=None,
            graph_state=[],
            proposal=prepared,
        )
        return conversation.id, conversation.approvals[0].id


def test_preparing_action_is_read_only_and_confirmation_applies_exactly_once(client, db_engine):
    project = client.post("/projects", json={"name": "Launch", "color": "blue"}).json()
    conversation_id, approval_id = _create_pending_approval(
        db_engine, project["id"], "create_task", {"project_id": project["id"], "title": "Draft announcement"}
    )

    with Session(db_engine) as db:
        assert db.scalar(select(func.count(Task.id)).where(Task.project_id == project["id"])) == 0

    approved = client.post(
        f"/assistant/conversations/{conversation_id}/approvals/{approval_id}/decision",
        json={"decision": "approve"},
    )
    assert approved.status_code == 200
    payload = approved.json()
    assert payload["approvals"][0]["status"] == "applied"
    assert len(payload["messages"]) == 4

    replayed = client.post(
        f"/assistant/conversations/{conversation_id}/approvals/{approval_id}/decision",
        json={"decision": "approve"},
    )
    assert replayed.status_code == 200
    assert len(replayed.json()["messages"]) == 4
    with Session(db_engine) as db:
        assert db.scalar(select(func.count(Task.id)).where(Task.project_id == project["id"])) == 1


def test_cancelled_action_and_expired_action_do_not_mutate_domain(client, db_engine):
    project = client.post("/projects", json={"name": "No changes", "color": "blue"}).json()
    cancelled_conversation, cancelled_id = _create_pending_approval(
        db_engine, project["id"], "create_task", {"project_id": project["id"], "title": "Do not create"}
    )
    cancelled = client.post(
        f"/assistant/conversations/{cancelled_conversation}/approvals/{cancelled_id}/decision",
        json={"decision": "cancel"},
    )
    assert cancelled.status_code == 200
    assert cancelled.json()["approvals"][0]["status"] == "cancelled"

    expired_conversation, expired_id = _create_pending_approval(
        db_engine,
        project["id"],
        "create_task",
        {"project_id": project["id"], "title": "Expired request"},
        expired=True,
    )
    expired = client.post(
        f"/assistant/conversations/{expired_conversation}/approvals/{expired_id}/decision",
        json={"decision": "approve"},
    )
    assert expired.status_code == 200
    assert expired.json()["approvals"][0]["status"] == "expired"
    with Session(db_engine) as db:
        assert db.scalar(select(func.count(Task.id)).where(Task.project_id == project["id"])) == 0


def test_changed_target_becomes_stale_without_applying_action(client, db_engine):
    project = client.post("/projects", json={"name": "Review", "color": "blue"}).json()
    task = client.post(
        f"/projects/{project['id']}/tasks", json={"title": "Existing step", "stageId": project["stages"][0]["id"]}
    ).json()
    conversation_id, approval_id = _create_pending_approval(
        db_engine,
        project["id"],
        "delete_task",
        {"project_id": project["id"], "task_id": task["id"]},
    )
    with Session(db_engine) as db:
        row = db.get(Task, task["id"])
        row.title = "Changed after review"
        db.commit()

    stale = client.post(
        f"/assistant/conversations/{conversation_id}/approvals/{approval_id}/decision",
        json={"decision": "approve"},
    )
    assert stale.status_code == 200
    assert stale.json()["approvals"][0]["status"] == "stale"
    with Session(db_engine) as db:
        assert db.get(Task, task["id"]) is not None


def test_stage_approval_preview_shows_exact_reassignment_and_role_effects(client, db_engine):
    project = client.post("/projects", json={"name": "Stages", "color": "blue"}).json()
    todo = next(stage for stage in project["stages"] if stage["name"] == "To Do")
    completed = next(stage for stage in project["stages"] if stage["name"] == "Completed")
    task = client.post(f"/projects/{project['id']}/tasks", json={
        "title": "Ready to move", "stageId": completed["id"],
    }).json()
    in_progress = next(stage for stage in project["stages"] if stage["name"] == "In Progress")
    owner_id = client.get("/auth/me").json()["user"]["id"]

    with Session(db_engine) as db:
        role_preview = prepare_action(db, owner_id, "update_project", {
            "project_id": project["id"], "changes": {"final_stage_id": in_progress["id"]},
        })
        role_values = {field["label"]: field["value"] for field in role_preview["preview"]["fields"]}
        assert role_values["Final stage"] == "Completed → In Progress"
        assert any("recalculated" in item for item in role_preview["preview"]["consequences"])
        assert db.get(Task, task["id"]).completed is True

        preview = prepare_action(db, owner_id, "delete_project_stage", {
            "project_id": project["id"], "stage_id": completed["id"], "target_stage_id": todo["id"],
        })
        values = {field["label"]: field["value"] for field in preview["preview"]["fields"]}
        assert values["Stage"] == "Completed"
        assert values["New final stage"] == "In Progress"
        assert values["Steps moved"] == "1"
        assert values["Move steps to"] == "To Do"
        assert any("recalculated" in item for item in preview["preview"]["consequences"])
        assert db.get(Task, task["id"]).stage_id == completed["id"]


def test_approval_endpoint_enforces_auth_csrf_and_owner_scope(client, db_engine):
    project = client.post("/projects", json={"name": "Private", "color": "blue"}).json()
    conversation_id, approval_id = _create_pending_approval(
        db_engine, project["id"], "create_task", {"project_id": project["id"], "title": "Private step"}
    )
    path = f"/assistant/conversations/{conversation_id}/approvals/{approval_id}/decision"

    response = client.post(path, json={"decision": "approve"}, headers={"X-CSRF-Token": "invalid"})
    assert response.status_code == 403

    wrong_approval = client.post(
        f"/assistant/conversations/{conversation_id}/approvals/{uuid4()}/decision",
        json={"decision": "cancel"},
    )
    assert wrong_approval.status_code == 404

    with Session(db_engine) as db:
        other = User(name="Other", email="other@example.com", password_hash="not-a-real-hash")
        db.add(other)
        db.flush()
        foreign_conversation = AssistantConversation(
            owner_id=other.id, title="Other user's chat", model_id="test-model", effort="medium",
        )
        db.add(foreign_conversation)
        db.flush()
        foreign_message = AssistantMessage(
            conversation_id=foreign_conversation.id,
            role="assistant",
            content="Hidden proposal",
            position=0,
            created_at=datetime.now(timezone.utc),
        )
        db.add(foreign_message)
        db.flush()
        foreign_approval = AssistantActionApproval(
            conversation_id=foreign_conversation.id,
            proposal_message_id=foreign_message.id,
            tool_name="create_task",
            arguments={},
            snapshot={},
            preview={"title": "Create step", "fields": [], "consequences": [], "destructive": False},
            status="pending",
            created_at=datetime.now(timezone.utc),
            expires_at=datetime.now(timezone.utc) + timedelta(minutes=5),
        )
        db.add(foreign_approval)
        db.commit()
        foreign_ids = (foreign_conversation.id, foreign_approval.id)

    cross_owner = client.post(
        f"/assistant/conversations/{foreign_ids[0]}/approvals/{foreign_ids[1]}/decision",
        json={"decision": "approve"},
    )
    assert cross_owner.status_code == 404


def test_approval_endpoint_requires_an_authenticated_session(client):
    client.cookies.clear()
    response = client.post(
        f"/assistant/conversations/{uuid4()}/approvals/{uuid4()}/decision",
        json={"decision": "approve"},
    )
    assert response.status_code == 401


def test_pending_approval_blocks_next_chat_message_before_model_call(client, db_engine, monkeypatch):
    project = client.post("/projects", json={"name": "Pending", "color": "blue"}).json()
    conversation_id, _approval_id = _create_pending_approval(
        db_engine, project["id"], "create_task", {"project_id": project["id"], "title": "Waiting"}
    )

    from types import SimpleNamespace
    from app.api import assistant as assistant_api
    from app.assistant import graph

    monkeypatch.setattr(assistant_api, "get_model_catalog", lambda: SimpleNamespace(models=[
        SimpleNamespace(id="test-model", available=True, supported_efforts=["medium"]),
    ]))
    invoked = False

    def should_not_run(**_kwargs):
        nonlocal invoked
        invoked = True
        raise AssertionError("The model must not run while an approval is pending")

    monkeypatch.setattr(graph, "run_agent", should_not_run)
    blocked = client.post("/assistant/chat", json={
        "message": "Yes", "conversationId": conversation_id, "modelId": "test-model", "effort": "medium",
    })
    assert blocked.status_code == 409
    assert invoked is False


def test_graph_guard_holds_protected_action_and_rejects_write_batches(client, db_engine, monkeypatch):
    from langchain_core.messages import AIMessage, ToolMessage
    from sqlalchemy.orm import sessionmaker

    from app.assistant import graph

    project = client.post("/projects", json={"name": "Graph guard", "color": "blue"}).json()
    owner_id = client.get("/auth/me").json()["user"]["id"]
    monkeypatch.setattr(graph, "SessionLocal", sessionmaker(bind=db_engine))

    protected = AIMessage(content="", tool_calls=[{
        "name": "create_task",
        "args": {"project_id": project["id"], "title": "Wait for approval"},
        "id": "create-1",
        "type": "tool_call",
    }])
    response = graph._guard_response({"messages": [protected]}, owner_id)
    assert response["proposal"]["tool_name"] == "create_task"
    assert isinstance(response["messages"][0], ToolMessage)
    assert response["messages"][0].tool_call_id == "create-1"
    with Session(db_engine) as db:
        assert db.scalar(select(func.count(Task.id)).where(Task.project_id == project["id"])) == 0

    mixed = AIMessage(content="", tool_calls=[
        {"name": "create_task", "args": {"project_id": project["id"], "title": "No batch writes"}, "id": "create-2", "type": "tool_call"},
        {"name": "update_project", "args": {"project_id": project["id"], "changes": {"name": "Changed"}}, "id": "update-2", "type": "tool_call"},
    ])
    rejected = graph._guard_response({"messages": [mixed]}, owner_id)
    assert rejected["proposal"] is None
    assert [message.tool_call_id for message in rejected["messages"][:-1]] == ["create-2", "update-2"]
    with Session(db_engine) as db:
        assert db.scalar(select(func.count(Task.id)).where(Task.project_id == project["id"])) == 0


def test_mcp_tools_share_schemas_and_scope_annotations(db_engine, client, monkeypatch):
    import asyncio
    from types import SimpleNamespace

    from sqlalchemy.orm import sessionmaker

    from app.mcp import server

    tools = asyncio.run(server.mcp.list_tools())
    assert len(tools) == 18
    by_name = {tool.name: tool for tool in tools}
    assert {"get_project", "transfer_task", "delete_project_stage", "update_subtask"}.issubset(by_name)
    assert by_name["get_project"].annotations.read_only_hint is True
    assert by_name["create_task"].annotations.destructive_hint is False
    assert by_name["delete_task"].annotations.destructive_hint is True
    assert by_name["delete_task"].annotations.open_world_hint is False
    monkeypatch.setattr(server, "SessionLocal", sessionmaker(bind=db_engine))

    project = client.post("/projects", json={"name": "MCP scope", "color": "blue"}).json()
    owner_id = client.get("/auth/me").json()["user"]["id"]
    monkeypatch.setattr(server, "get_access_token", lambda: SimpleNamespace(subject=owner_id, scopes=["daylight:read"]))
    try:
        by_name["create_task"].fn(project_id=project["id"], title="Denied write")
    except PermissionError:
        pass
    else:
        raise AssertionError("A read-only token must not create a step")

    monkeypatch.setattr(server, "get_access_token", lambda: SimpleNamespace(subject=owner_id, scopes=["daylight:write"]))
    created = by_name["create_task"].fn(project_id=project["id"], title="Authorized write")
    assert created["title"] == "Authorized write"
