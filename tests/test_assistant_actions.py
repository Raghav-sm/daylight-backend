import pytest
from pydantic import ValidationError
from sqlalchemy.orm import Session

from app.assistant.actions import (
    create_task_action,
    list_project_tasks_action,
    list_projects_action,
    move_task_action,
    run_action,
)
from app.assistant.tool_inputs import classify_action
from app.models import User
from app.schemas.project import ProjectCreate
from app.services import project_service, task_service


def _create_user(db: Session, email: str, name: str = "User") -> User:
    user = User(name=name, email=email, password_hash="not-a-real-hash")
    db.add(user)
    db.commit()
    db.refresh(user)
    return user


def test_move_task_action_returns_updated_stage_with_expire_on_commit_false(db_engine):
    with Session(db_engine, expire_on_commit=False) as db:
        owner = _create_user(db, "owner@example.com")
        project = project_service.create_project(db, ProjectCreate(name="Daylight"), owner.id)

        created = create_task_action(db, owner.id, "Daylight", "Authentication", priority="high")
        assert created["ok"] is True
        assert created["stage"] == "To Do"
        assert created["completed"] is False

        moved_progress = move_task_action(db, owner.id, "Daylight", "Authentication", "In Progress")
        assert moved_progress["ok"] is True
        assert moved_progress["stage"] == "In Progress"
        assert moved_progress["completed"] is False

        # Reading tasks populates task.stage in the session before moving again.
        listed = list_project_tasks_action(db, owner.id, "Daylight")
        assert listed["ok"] is True
        assert listed["tasks"][0]["stage"] == "In Progress"

        moved_completed = move_task_action(
            db,
            owner.id,
            "Daylight",
            "Authentication",
            "Completed",
            current_stage="In Progress",
        )
        assert moved_completed["ok"] is True
        assert moved_completed["stage"] == "Completed"
        assert moved_completed["completed"] is True
        assert moved_completed["project"] == project.name


def test_actions_are_owner_scoped(db_engine):
    with Session(db_engine, expire_on_commit=False) as db:
        alice = _create_user(db, "alice@example.com", "Alice")
        bob = _create_user(db, "bob@example.com", "Bob")
        project_service.create_project(db, ProjectCreate(name="Secret"), alice.id)
        create_task_action(db, alice.id, "Secret", "Private task")

        assert list_projects_action(db, bob.id) == []
        assert list_project_tasks_action(db, bob.id, "Secret")["ok"] is False
        assert move_task_action(db, bob.id, "Secret", "Private task", "Completed")["ok"] is False


def test_expanded_goal_step_stage_and_checklist_actions(db_engine):
    with Session(db_engine, expire_on_commit=False) as db:
        owner = _create_user(db, "actions@example.com")
        created_goal = run_action(db, owner.id, "create_project", {"name": "Launch"})
        assert created_goal["ok"] is True
        source_id = created_goal["id"]
        source = project_service.get_project(db, source_id, owner.id)
        assert [stage.name for stage in source.stages] == ["To Do", "In Progress", "Completed"]

        renamed = run_action(db, owner.id, "update_project", {
            "project_id": source_id, "changes": {"name": "Product launch"},
        })
        assert renamed["name"] == "Product launch"
        goal_read = run_action(db, owner.id, "get_project", {"project_id": source_id})
        assert goal_read["name"] == "Product launch"
        assert goal_read["taskCount"] == 0 and goal_read["incompleteTaskCount"] == 0

        destination = run_action(db, owner.id, "create_project", {"name": "Operations"})
        made_step = run_action(db, owner.id, "create_task", {
            "project_id": source_id, "title": "Prepare email", "due_date": "2026-12-10",
            "due_time": "09:30:00", "priority": "high",
        })
        assert made_step["stage"] == "To Do"
        step_id = made_step["id"]
        assert run_action(db, owner.id, "get_task", {"project_id": source_id, "task_id": step_id})["dueTime"] == "09:30:00"

        edited = run_action(db, owner.id, "update_task", {
            "project_id": source_id, "task_id": step_id,
            "changes": {"due_date": None, "due_time": None, "priority": "medium"},
        })
        assert edited["dueDate"] is None and edited["dueTime"] is None
        assert edited["priority"] == "medium"

        moved = run_action(db, owner.id, "move_task", {
            "project_id": source_id, "task_id": step_id, "stage_name": "In Progress",
        })
        assert moved["stage"] == "In Progress"

        transferred = run_action(db, owner.id, "transfer_task", {
            "project_id": source_id, "task_id": step_id,
            "destination_project_id": destination["id"],
        })
        assert transferred["projectId"] == destination["id"]
        assert transferred["stage"] == "To Do"

        review = run_action(db, owner.id, "add_project_stage", {
            "project_id": destination["id"], "name": "Review", "color": "violet",
        })
        assert review["name"] == "Review"
        review_step = run_action(db, owner.id, "create_task", {
            "project_id": destination["id"], "title": "Review launch", "stage_id": review["id"],
        })
        stage_ids = [item["id"] for item in run_action(db, owner.id, "get_project", {"project_id": destination["id"]})["stages"]]
        reordered = run_action(db, owner.id, "reorder_project_stages", {
            "project_id": destination["id"], "stage_ids": list(reversed(stage_ids)),
        })
        assert [item["id"] for item in reordered["stages"]] == list(reversed(stage_ids))

        deleted_stage = run_action(db, owner.id, "delete_project_stage", {
            "project_id": destination["id"], "stage_id": review["id"],
            "target_stage_name": "To Do",
        })
        assert deleted_stage["ok"] is True
        assert task_service.get_task(db, review_step["id"], owner.id).stage.name == "To Do"

        added = run_action(db, owner.id, "add_subtask", {
            "project_id": destination["id"], "task_id": step_id, "title": "Check links",
        })
        subtask_id = added["subtasks"][0]["id"]
        edited_checklist = run_action(db, owner.id, "update_subtask", {
            "project_id": destination["id"], "task_id": step_id,
            "subtask_id": subtask_id, "title": "Verify links", "completed": True,
        })
        assert edited_checklist["subtasks"][0]["title"] == "Verify links"
        assert edited_checklist["subtasks"][0]["completed"] is True
        removed_checklist = run_action(db, owner.id, "delete_subtask", {
            "project_id": destination["id"], "task_id": step_id, "subtask_id": subtask_id,
        })
        assert removed_checklist["subtasks"] == []

        blocked_goal_delete = run_action(db, owner.id, "delete_project", {"project_id": destination["id"]})
        assert blocked_goal_delete["ok"] is False
        assert run_action(db, owner.id, "delete_task", {"project_id": destination["id"], "task_id": step_id})["ok"] is True
        assert run_action(db, owner.id, "delete_task", {"project_id": destination["id"], "task_id": review_step["id"]})["ok"] is True
        assert run_action(db, owner.id, "delete_project", {"project_id": destination["id"]})["ok"] is True
        assert run_action(db, owner.id, "delete_project", {"project_id": source_id})["ok"] is True


def test_action_selection_is_ambiguous_safe_and_owner_scoped(db_engine):
    with Session(db_engine, expire_on_commit=False) as db:
        alice = _create_user(db, "alice-actions@example.com", "Alice")
        bob = _create_user(db, "bob-actions@example.com", "Bob")
        project = project_service.create_project(db, ProjectCreate(name="Inbox"), alice.id)
        one = run_action(db, alice.id, "create_task", {"project_id": project.id, "title": "Same title"})
        two = run_action(db, alice.id, "create_task", {"project_id": project.id, "title": "Same title"})

        ambiguous = run_action(db, alice.id, "get_task", {"project_id": project.id, "task_title": "same title"})
        assert ambiguous["ok"] is False
        assert {item["id"] for item in ambiguous["matches"]} == {one["id"], two["id"]}
        foreign = run_action(db, bob.id, "get_task", {"project_id": project.id, "task_id": one["id"]})
        assert foreign["ok"] is False


def test_chat_action_policy_and_update_schemas_keep_protected_fields_out_of_generic_patches():
    assert classify_action("get_project", {"project_name": "Launch"}) == "read"
    assert classify_action("move_task", {
        "project_name": "Launch", "task_title": "Draft", "stage_name": "In Progress",
    }) == "immediate_write"
    assert classify_action("create_task", {"project_name": "Launch", "title": "Draft"}) == "approval_required"
    assert classify_action("update_project", {
        "project_name": "Launch", "changes": {"final_stage_id": "stage-id"},
    }) == "approval_required"

    with pytest.raises(ValidationError):
        classify_action("update_task", {
            "project_name": "Launch", "task_title": "Draft", "changes": {"stage_id": "stage-id"},
        })
    with pytest.raises(ValidationError):
        classify_action("update_project", {
            "project_name": "Launch", "changes": {"arbitrary_field": True},
        })
    with pytest.raises(ValueError):
        classify_action("not_a_tool", {})
