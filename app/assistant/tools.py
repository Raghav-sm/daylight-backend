from datetime import date, time
from typing import Literal

from langchain_core.tools import tool

from app.assistant.actions import run_action
from app.assistant.tool_inputs import (
    AddProjectStageInput,
    AddSubtaskInput,
    CreateProjectInput,
    CreateTaskInput,
    DeleteProjectInput,
    DeleteProjectStageInput,
    DeleteSubtaskInput,
    DeleteTaskInput,
    GetProjectInput,
    GetTaskInput,
    ListProjectTasksInput,
    ListProjectsInput,
    MoveTaskInput,
    ProjectChanges,
    ReorderProjectStagesInput,
    TaskChanges,
    TransferTaskInput,
    UpdateProjectInput,
    UpdateSubtaskInput,
    UpdateTaskInput,
)
from app.database import SessionLocal

TOOL_DESCRIPTIONS = {
    "list_projects": "List the signed-in user's goals and stages.",
    "get_project": "Read a goal's details and stage configuration.",
    "create_project": "Create a goal with default stages.",
    "update_project": "Edit a goal name or color, or designate its initial/final stages.",
    "delete_project": "Delete an empty goal.",
    "list_project_tasks": "List steps in a goal.",
    "get_task": "Read a step, including notes and checklist.",
    "create_task": "Create a step in a goal.",
    "update_task": "Edit a step's title, notes, priority, due date, time, or completion.",
    "move_task": "Move a step to a stage in its current goal.",
    "transfer_task": "Move a step to another goal.",
    "delete_task": "Delete a step and its checklist.",
    "add_project_stage": "Add a stage to a goal.",
    "reorder_project_stages": "Reorder every stage in a goal.",
    "delete_project_stage": "Delete a stage and move its steps to a different stage when needed.",
    "add_subtask": "Add a checklist item to a step.",
    "update_subtask": "Rename a checklist item or change whether it is complete.",
    "delete_subtask": "Delete a checklist item.",
}


def build_tools(owner_id: str):
    """Build per-user tools; authenticated identity is closed over, never model-supplied."""

    def run(tool_name: str, arguments: dict):
        with SessionLocal() as db:
            return run_action(db, owner_id, tool_name, arguments)

    # --- Goals ---

    @tool(args_schema=ListProjectsInput)
    def list_projects() -> list[dict]:
        """List the signed-in user's goals and stages."""
        return run("list_projects", {})

    @tool(args_schema=GetProjectInput)
    def get_project(
        project_name: str | None = None,
        project_id: str | None = None,
    ) -> dict:
        """Read a goal's details and stage configuration."""
        return run("get_project", {
            "project_name": project_name,
            "project_id": project_id,
        })

    @tool(args_schema=CreateProjectInput)
    def create_project(
        name: str,
        color: str = "blue",
    ) -> dict:
        """Create a goal with default stages."""
        return run("create_project", {
            "name": name,
            "color": color,
        })

    @tool(args_schema=UpdateProjectInput)
    def update_project(
        changes: ProjectChanges,
        project_name: str | None = None,
        project_id: str | None = None,
    ) -> dict:
        """Edit a goal name or color, or designate its initial/final stages."""
        return run("update_project", {
            "project_name": project_name,
            "project_id": project_id,
            "changes": changes,
        })

    @tool(args_schema=DeleteProjectInput)
    def delete_project(
        project_name: str | None = None,
        project_id: str | None = None,
    ) -> dict:
        """Delete an empty goal."""
        return run("delete_project", {
            "project_name": project_name,
            "project_id": project_id,
        })

    # --- Steps ---

    @tool(args_schema=ListProjectTasksInput)
    def list_project_tasks(
        project_name: str | None = None,
        project_id: str | None = None,
    ) -> dict:
        """List steps in a goal."""
        return run("list_project_tasks", {
            "project_name": project_name,
            "project_id": project_id,
        })

    @tool(args_schema=GetTaskInput)
    def get_task(
        project_name: str | None = None,
        project_id: str | None = None,
        task_title: str | None = None,
        task_id: str | None = None,
        current_stage: str | None = None,
    ) -> dict:
        """Read a step, including notes and checklist."""
        return run("get_task", {
            "project_name": project_name,
            "project_id": project_id,
            "task_title": task_title,
            "task_id": task_id,
            "current_stage": current_stage,
        })

    @tool(args_schema=CreateTaskInput)
    def create_task(
        title: str,
        project_name: str | None = None,
        project_id: str | None = None,
        notes: str = "",
        due_date: date | None = None,
        due_time: time | None = None,
        priority: Literal["none", "low", "medium", "high"] = "none",
        stage_id: str | None = None,
        stage_name: str | None = None,
        clear_stage: bool = False,
    ) -> dict:
        """Create a step in a goal."""
        return run("create_task", {
            "project_name": project_name,
            "project_id": project_id,
            "title": title,
            "notes": notes,
            "due_date": due_date,
            "due_time": due_time,
            "priority": priority,
            "stage_id": stage_id,
            "stage_name": stage_name,
            "clear_stage": clear_stage,
        })

    @tool(args_schema=UpdateTaskInput)
    def update_task(
        changes: TaskChanges,
        project_name: str | None = None,
        project_id: str | None = None,
        task_title: str | None = None,
        task_id: str | None = None,
        current_stage: str | None = None,
    ) -> dict:
        """Edit a step's title, notes, priority, due date, time, or completion."""
        return run("update_task", {
            "project_name": project_name,
            "project_id": project_id,
            "task_title": task_title,
            "task_id": task_id,
            "current_stage": current_stage,
            "changes": changes,
        })

    @tool(args_schema=MoveTaskInput)
    def move_task(
        stage_name: str,
        project_name: str | None = None,
        project_id: str | None = None,
        task_title: str | None = None,
        task_id: str | None = None,
        current_stage: str | None = None,
    ) -> dict:
        """Move a step to a stage in its current goal."""
        return run("move_task", {
            "project_name": project_name,
            "project_id": project_id,
            "task_title": task_title,
            "task_id": task_id,
            "current_stage": current_stage,
            "stage_name": stage_name,
        })

    @tool(args_schema=TransferTaskInput)
    def transfer_task(
        project_name: str | None = None,
        project_id: str | None = None,
        task_title: str | None = None,
        task_id: str | None = None,
        current_stage: str | None = None,
        destination_project_name: str | None = None,
        destination_project_id: str | None = None,
        destination_stage_name: str | None = None,
        destination_stage_id: str | None = None,
        clear_stage: bool = False,
    ) -> dict:
        """Move a step to another goal."""
        return run("transfer_task", {
            "project_name": project_name,
            "project_id": project_id,
            "task_title": task_title,
            "task_id": task_id,
            "current_stage": current_stage,
            "destination_project_name": destination_project_name,
            "destination_project_id": destination_project_id,
            "destination_stage_name": destination_stage_name,
            "destination_stage_id": destination_stage_id,
            "clear_stage": clear_stage,
        })

    @tool(args_schema=DeleteTaskInput)
    def delete_task(
        project_name: str | None = None,
        project_id: str | None = None,
        task_title: str | None = None,
        task_id: str | None = None,
        current_stage: str | None = None,
    ) -> dict:
        """Delete a step and its checklist."""
        return run("delete_task", {
            "project_name": project_name,
            "project_id": project_id,
            "task_title": task_title,
            "task_id": task_id,
            "current_stage": current_stage,
        })

    # --- Stages ---

    @tool(args_schema=AddProjectStageInput)
    def add_project_stage(
        name: str,
        color: str,
        project_name: str | None = None,
        project_id: str | None = None,
    ) -> dict:
        """Add a stage to a goal."""
        return run("add_project_stage", {
            "project_name": project_name,
            "project_id": project_id,
            "name": name,
            "color": color,
        })

    @tool(args_schema=ReorderProjectStagesInput)
    def reorder_project_stages(
        stage_ids: list[str],
        project_name: str | None = None,
        project_id: str | None = None,
    ) -> dict:
        """Reorder every stage in a goal."""
        return run("reorder_project_stages", {
            "project_name": project_name,
            "project_id": project_id,
            "stage_ids": stage_ids,
        })

    @tool(args_schema=DeleteProjectStageInput)
    def delete_project_stage(
        project_name: str | None = None,
        project_id: str | None = None,
        stage_id: str | None = None,
        stage_name: str | None = None,
        target_stage_id: str | None = None,
        target_stage_name: str | None = None,
    ) -> dict:
        """Delete a stage and move its steps to a different stage when needed."""
        return run("delete_project_stage", {
            "project_name": project_name,
            "project_id": project_id,
            "stage_id": stage_id,
            "stage_name": stage_name,
            "target_stage_id": target_stage_id,
            "target_stage_name": target_stage_name,
        })

    # --- Checklist items ---

    @tool(args_schema=AddSubtaskInput)
    def add_subtask(
        title: str,
        project_name: str | None = None,
        project_id: str | None = None,
        task_title: str | None = None,
        task_id: str | None = None,
        current_stage: str | None = None,
    ) -> dict:
        """Add a checklist item to a step."""
        return run("add_subtask", {
            "project_name": project_name,
            "project_id": project_id,
            "task_title": task_title,
            "task_id": task_id,
            "current_stage": current_stage,
            "title": title,
        })

    @tool(args_schema=UpdateSubtaskInput)
    def update_subtask(
        project_name: str | None = None,
        project_id: str | None = None,
        task_title: str | None = None,
        task_id: str | None = None,
        current_stage: str | None = None,
        subtask_id: str | None = None,
        subtask_title: str | None = None,
        title: str | None = None,
        completed: bool | None = None,
    ) -> dict:
        """Rename a checklist item or change whether it is complete."""
        arguments = {
            "project_name": project_name,
            "project_id": project_id,
            "task_title": task_title,
            "task_id": task_id,
            "current_stage": current_stage,
            "subtask_id": subtask_id,
            "subtask_title": subtask_title,
        }
        if title is not None:
            arguments["title"] = title
        if completed is not None:
            arguments["completed"] = completed
        return run("update_subtask", arguments)

    @tool(args_schema=DeleteSubtaskInput)
    def delete_subtask(
        project_name: str | None = None,
        project_id: str | None = None,
        task_title: str | None = None,
        task_id: str | None = None,
        current_stage: str | None = None,
        subtask_id: str | None = None,
        subtask_title: str | None = None,
    ) -> dict:
        """Delete a checklist item."""
        return run("delete_subtask", {
            "project_name": project_name,
            "project_id": project_id,
            "task_title": task_title,
            "task_id": task_id,
            "current_stage": current_stage,
            "subtask_id": subtask_id,
            "subtask_title": subtask_title,
        })

    return [
        list_projects,
        get_project,
        create_project,
        update_project,
        delete_project,
        list_project_tasks,
        get_task,
        create_task,
        update_task,
        move_task,
        transfer_task,
        delete_task,
        add_project_stage,
        reorder_project_stages,
        delete_project_stage,
        add_subtask,
        update_subtask,
        delete_subtask,
    ]
