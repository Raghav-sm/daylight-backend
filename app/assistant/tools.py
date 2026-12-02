from typing import Literal

from langchain.tools import tool

from app.assistant.actions import (
    create_task_action,
    list_project_tasks_action,
    list_projects_action,
    move_task_action,
)
from app.database import SessionLocal


def build_tools(owner_id: str):
    """Build per-user tools; authenticated identity is closed over, never model-supplied."""

    @tool
    def list_projects() -> list[dict]:
        """List the signed-in user's goals, stages, and step counts."""
        with SessionLocal() as db:
            return list_projects_action(db, owner_id)

    @tool
    def list_project_tasks(project_name: str) -> dict:
        """List steps in one of the signed-in user's goals by its exact goal name."""
        with SessionLocal() as db:
            return list_project_tasks_action(db, owner_id, project_name)

    @tool
    def create_task(
        project_name: str,
        title: str,
        notes: str = "",
        priority: Literal["none", "low", "medium", "high"] = "none",
    ) -> dict:
        """Create a step in one of the user's goals. Use the exact goal name from list_projects."""
        with SessionLocal() as db:
            return create_task_action(db, owner_id, project_name, title, notes, priority)

    @tool
    def move_task(
        project_name: str,
        task_title: str,
        stage_name: str,
        current_stage: str | None = None,
    ) -> dict:
        """Move one step to a stage using exact goal, step, and stage names; use current_stage to distinguish duplicates."""
        with SessionLocal() as db:
            return move_task_action(db, owner_id, project_name, task_title, stage_name, current_stage)

    return [list_projects, list_project_tasks, create_task, move_task]
