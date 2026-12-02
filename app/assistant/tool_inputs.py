from datetime import date, time
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, model_validator


class ToolInput(BaseModel):
    model_config = ConfigDict(extra="forbid")


class GoalSelector(ToolInput):
    project_name: str | None = Field(default=None, min_length=1, max_length=255)
    project_id: str | None = None

    @model_validator(mode="after")
    def has_selector(self):
        if not self.project_name and not self.project_id:
            raise ValueError("Provide project_name or project_id.")
        return self


class StepSelector(GoalSelector):
    task_title: str | None = Field(default=None, min_length=1, max_length=255)
    task_id: str | None = None
    current_stage: str | None = Field(default=None, min_length=1, max_length=100)

    @model_validator(mode="after")
    def has_step_selector(self):
        if not self.task_title and not self.task_id:
            raise ValueError("Provide task_title or task_id.")
        return self


class ListProjectsInput(ToolInput):
    pass


class GetProjectInput(GoalSelector):
    pass


class CreateProjectInput(ToolInput):
    name: str = Field(min_length=1, max_length=255)
    color: str = Field(default="blue", min_length=1, max_length=50)


class ProjectChanges(ToolInput):
    name: str | None = Field(default=None, min_length=1, max_length=255)
    color: str | None = Field(default=None, min_length=1, max_length=50)
    initial_stage_id: str | None = None
    final_stage_id: str | None = None

    @model_validator(mode="after")
    def validate_patch(self):
        if not self.model_fields_set:
            raise ValueError("Provide at least one goal field to update.")
        if any(getattr(self, field) is None for field in self.model_fields_set):
            raise ValueError("Goal fields cannot be null.")
        return self


class UpdateProjectInput(GoalSelector):
    changes: ProjectChanges


class DeleteProjectInput(GoalSelector):
    pass


class ListProjectTasksInput(GoalSelector):
    pass


class GetTaskInput(StepSelector):
    pass


class CreateTaskInput(GoalSelector):
    title: str = Field(min_length=1, max_length=255)
    notes: str = ""
    due_date: date | None = None
    due_time: time | None = None
    priority: Literal["none", "low", "medium", "high"] = "none"
    stage_id: str | None = None
    stage_name: str | None = None
    clear_stage: bool = False

    @model_validator(mode="after")
    def validate_stage(self):
        if self.stage_id and self.stage_name:
            raise ValueError("Provide stage_id or stage_name, not both.")
        if self.clear_stage and (self.stage_id or self.stage_name):
            raise ValueError("clear_stage cannot be combined with a stage selector.")
        if self.due_time is not None and self.due_date is None:
            raise ValueError("due_time requires due_date.")
        return self


class TaskChanges(ToolInput):
    title: str | None = Field(default=None, min_length=1, max_length=255)
    notes: str | None = None
    priority: Literal["none", "low", "medium", "high"] | None = None
    completed: bool | None = None
    due_date: date | None = None
    due_time: time | None = None

    @model_validator(mode="after")
    def validate_patch(self):
        if not self.model_fields_set:
            raise ValueError("Provide at least one step field to update.")
        nullable = {"due_date", "due_time"}
        if any(getattr(self, field) is None for field in self.model_fields_set - nullable):
            raise ValueError("Only due_date and due_time can be cleared.")
        if "due_date" in self.model_fields_set and self.due_date is None and self.due_time is not None:
            raise ValueError("Clear due_time when clearing due_date.")
        return self


class UpdateTaskInput(StepSelector):
    changes: TaskChanges


class MoveTaskInput(StepSelector):
    stage_name: str = Field(min_length=1, max_length=100)


class TransferTaskInput(StepSelector):
    destination_project_name: str | None = Field(default=None, min_length=1, max_length=255)
    destination_project_id: str | None = None
    destination_stage_name: str | None = Field(default=None, min_length=1, max_length=100)
    destination_stage_id: str | None = None
    clear_stage: bool = False

    @model_validator(mode="after")
    def validate_destination(self):
        if not self.destination_project_name and not self.destination_project_id:
            raise ValueError("Provide a destination project name or ID.")
        if self.destination_stage_name and self.destination_stage_id:
            raise ValueError("Provide destination_stage_name or destination_stage_id, not both.")
        if self.clear_stage and (self.destination_stage_name or self.destination_stage_id):
            raise ValueError("clear_stage cannot be combined with a destination stage.")
        return self


class DeleteTaskInput(StepSelector):
    pass


class AddProjectStageInput(GoalSelector):
    name: str = Field(min_length=1, max_length=100)
    color: str = Field(min_length=1, max_length=30)


class ReorderProjectStagesInput(GoalSelector):
    stage_ids: list[str] = Field(min_length=1)


class DeleteProjectStageInput(GoalSelector):
    stage_id: str | None = None
    stage_name: str | None = Field(default=None, min_length=1, max_length=100)
    target_stage_id: str | None = None
    target_stage_name: str | None = Field(default=None, min_length=1, max_length=100)


class AddSubtaskInput(StepSelector):
    title: str = Field(min_length=1, max_length=255)


class UpdateSubtaskInput(StepSelector):
    subtask_id: str | None = None
    subtask_title: str | None = Field(default=None, min_length=1, max_length=255)
    title: str | None = Field(default=None, min_length=1, max_length=255)
    completed: bool | None = None

    @model_validator(mode="after")
    def validate_change(self):
        if not self.subtask_id and not self.subtask_title:
            raise ValueError("Provide subtask_id or subtask_title.")
        if "title" in self.model_fields_set and self.title is None:
            raise ValueError("A checklist item title cannot be null.")
        if "completed" in self.model_fields_set and self.completed is None:
            raise ValueError("Checklist completion cannot be null.")
        if self.title is None and self.completed is None:
            raise ValueError("Provide a new title or completion state.")
        return self


class DeleteSubtaskInput(StepSelector):
    subtask_id: str | None = None
    subtask_title: str | None = Field(default=None, min_length=1, max_length=255)

    @model_validator(mode="after")
    def has_subtask_selector(self):
        if not self.subtask_id and not self.subtask_title:
            raise ValueError("Provide subtask_id or subtask_title.")
        return self


TOOL_INPUTS = {
    "list_projects": ListProjectsInput,
    "get_project": GetProjectInput,
    "create_project": CreateProjectInput,
    "update_project": UpdateProjectInput,
    "delete_project": DeleteProjectInput,
    "list_project_tasks": ListProjectTasksInput,
    "get_task": GetTaskInput,
    "create_task": CreateTaskInput,
    "update_task": UpdateTaskInput,
    "move_task": MoveTaskInput,
    "transfer_task": TransferTaskInput,
    "delete_task": DeleteTaskInput,
    "add_project_stage": AddProjectStageInput,
    "reorder_project_stages": ReorderProjectStagesInput,
    "delete_project_stage": DeleteProjectStageInput,
    "add_subtask": AddSubtaskInput,
    "update_subtask": UpdateSubtaskInput,
    "delete_subtask": DeleteSubtaskInput,
}

READ_TOOLS = {"list_projects", "get_project", "list_project_tasks", "get_task"}
APPROVAL_TOOLS = {
    "create_project", "delete_project", "create_task", "transfer_task", "delete_task",
    "add_project_stage", "reorder_project_stages", "delete_project_stage", "add_subtask", "delete_subtask",
}


def requires_approval(tool_name: str, arguments: dict) -> bool:
    if tool_name not in TOOL_INPUTS:
        raise ValueError(f"Unknown action: {tool_name}")
    if tool_name == "update_project":
        return bool({"initial_stage_id", "final_stage_id"} & arguments.get("changes", {}).keys())
    return tool_name in APPROVAL_TOOLS


def classify_action(tool_name: str, arguments: dict) -> Literal["read", "immediate_write", "approval_required"]:
    """Validate a call and return the one policy used by the chat tool guard."""
    if tool_name not in TOOL_INPUTS:
        raise ValueError(f"Unknown action: {tool_name}")
    parsed = TOOL_INPUTS[tool_name].model_validate(arguments)
    normalized = parsed.model_dump(mode="python", exclude_unset=True)
    if tool_name in READ_TOOLS:
        return "read"
    if requires_approval(tool_name, normalized):
        return "approval_required"
    return "immediate_write"
