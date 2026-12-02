from datetime import date, datetime, time, timedelta, timezone

from fastapi import HTTPException
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.assistant.actions import _resolve_project_selector, _resolve_stage, _resolve_task, run_action
from app.assistant.tool_inputs import TOOL_INPUTS
from app.models import PlanActivity, Project, Task
from app.services import project_service, task_service


def _json_value(value):
    if isinstance(value, (date, datetime, time)):
        return value.isoformat()
    if isinstance(value, dict):
        return {key: _json_value(item) for key, item in value.items()}
    if isinstance(value, list):
        return [_json_value(item) for item in value]
    return value


def _project_snapshot(project: Project) -> dict:
    return {
        "id": project.id,
        "name": project.name,
        "color": project.color,
        "initialStageId": project.initial_stage_id,
        "finalStageId": project.final_stage_id,
        "stages": [
            {"id": row.id, "name": row.name, "color": row.color, "position": row.position}
            for row in project.stages
        ],
    }


def _task_snapshot(task: Task) -> dict:
    return {
        "id": task.id,
        "projectId": task.project_id,
        "title": task.title,
        "notes": task.notes,
        "dueDate": _json_value(task.due_date),
        "dueTime": _json_value(task.due_time),
        "priority": task.priority,
        "completed": task.completed,
        "stageId": task.stage_id,
        "subtasks": [
            {"id": item.id, "title": item.title, "completed": item.completed}
            for item in task.subtasks
        ],
    }


def _snapshot(db: Session, owner_id: str, tool_name: str, arguments: dict) -> dict:
    snapshot = {}
    project_ids = list(dict.fromkeys(
        value for value in (arguments.get("project_id"), arguments.get("destination_project_id")) if value
    ))
    projects = {}
    for project_id in project_ids:
        projects[project_id] = project_service.get_project(db, project_id, owner_id)
    if projects:
        snapshot["projects"] = [_project_snapshot(projects[key]) for key in project_ids]

    task_id = arguments.get("task_id")
    if task_id:
        task = db.scalar(
            select(Task).join(Project, Task.project_id == Project.id)
            .where(Task.id == task_id, Project.owner_id == owner_id)
        )
        if task is None:
            raise HTTPException(404, "Step not found")
        task = task_service.get_task(db, task.id, owner_id)
        snapshot["task"] = _task_snapshot(task)
        if tool_name == "delete_task":
            snapshot["linkedPlanActivityIds"] = sorted(db.scalars(
                select(PlanActivity.id).where(PlanActivity.task_id == task.id, PlanActivity.owner_id == owner_id)
            ).all())

    if tool_name == "delete_project":
        snapshot["goalStepIds"] = sorted(db.scalars(select(Task.id).where(Task.project_id == project_ids[0])).all())
    if tool_name == "delete_project_stage":
        snapshot["stageTaskIds"] = sorted(db.scalars(
            select(Task.id).where(Task.stage_id == arguments["stage_id"])
        ).all())
    effective_changes = (
        project_service.calculate_project_stage_roles(projects[project_ids[0]], arguments.get("changes", {}))
        if tool_name == "update_project"
        else {}
    )
    if tool_name == "update_project" and "final_stage_id" in effective_changes:
        snapshot["goalTasks"] = [
            {"id": item.id, "stageId": item.stage_id, "completed": item.completed, "completedAt": _json_value(item.completed_at)}
            for item in db.scalars(select(Task).where(Task.project_id == project_ids[0]).order_by(Task.id))
        ]
    return snapshot


def _canonical_arguments(db: Session, owner_id: str, tool_name: str, raw: dict) -> dict:
    args = TOOL_INPUTS[tool_name].model_validate(raw).model_dump(mode="python", exclude_unset=True)
    if tool_name == "create_project":
        return _json_value(args)

    project, error = _resolve_project_selector(db, owner_id, args)
    if error:
        raise HTTPException(422, error["message"])
    args["project_id"] = project.id
    args.pop("project_name", None)

    step_tools = {
        "get_task", "update_task", "move_task", "transfer_task", "delete_task",
        "add_subtask", "update_subtask", "delete_subtask",
    }
    if tool_name in step_tools:
        task, error = _resolve_task(db, owner_id, project, args)
        if error:
            raise HTTPException(422, error["message"])
        args["task_id"] = task.id
        args.pop("task_title", None)
        args.pop("current_stage", None)

    if tool_name == "transfer_task":
        destination, error = _resolve_project_selector(db, owner_id, {
            "project_id": args.get("destination_project_id"),
            "project_name": args.get("destination_project_name"),
        })
        if error:
            raise HTTPException(422, error["message"])
        args["destination_project_id"] = destination.id
        args.pop("destination_project_name", None)
        if args.get("destination_stage_id") or args.get("destination_stage_name"):
            stage, error = _resolve_stage(
                destination, args.get("destination_stage_id"), args.get("destination_stage_name")
            )
            if error:
                raise HTTPException(422, error["message"])
            args["destination_stage_id"] = stage.id
            args.pop("destination_stage_name", None)

    if tool_name in {"create_task", "delete_project_stage"} and (args.get("stage_id") or args.get("stage_name")):
        stage, error = _resolve_stage(project, args.get("stage_id"), args.get("stage_name"))
        if error:
            raise HTTPException(422, error["message"])
        args["stage_id"] = stage.id
        args.pop("stage_name", None)

    if tool_name == "delete_project_stage":
        if not args.get("stage_id"):
            raise HTTPException(422, "Provide stage_name or stage_id.")
        if args.get("target_stage_id") or args.get("target_stage_name"):
            stage, error = _resolve_stage(project, args.get("target_stage_id"), args.get("target_stage_name"))
            if error:
                raise HTTPException(422, error["message"])
            args["target_stage_id"] = stage.id
            args.pop("target_stage_name", None)
    return _json_value(args)


def _preview(db: Session, owner_id: str, tool_name: str, args: dict) -> dict:
    if tool_name == "create_project":
        return {
            "title": "Create goal",
            "fields": [{"label": "Goal", "value": args["name"]}],
            "consequences": ["The default To Do, In Progress, and Completed stages will be added."],
            "destructive": False,
        }
    project = project_service.get_project(db, args["project_id"], owner_id)
    fields = [{"label": "Goal", "value": project.name}]
    consequences = []
    titles = {
        "create_task": "Create step", "delete_project": "Delete goal", "delete_task": "Delete step",
        "add_project_stage": "Add stage", "reorder_project_stages": "Reorder stages",
        "delete_project_stage": "Delete stage", "transfer_task": "Move step to another goal",
        "add_subtask": "Add checklist item", "delete_subtask": "Delete checklist item",
        "update_project": "Update goal",
    }
    destructive = tool_name in {"delete_project", "delete_task", "delete_project_stage", "delete_subtask"}
    if tool_name == "create_task":
        fields.append({"label": "Step", "value": args["title"]})
        stage = next((item for item in project.stages if item.id == args.get("stage_id")), None)
        if stage is None and not args.get("clear_stage"):
            stage = next((item for item in project.stages if item.id == project.initial_stage_id), None)
        fields.append({"label": "Stage", "value": stage.name if stage else "No stage"})
        if args.get("notes"):
            fields.append({"label": "Notes", "value": args["notes"]})
        fields.append({"label": "Priority", "value": args.get("priority", "none").title()})
        if args.get("due_date"):
            fields.append({"label": "Due date", "value": args["due_date"]})
        if args.get("due_time"):
            fields.append({"label": "Due time", "value": args["due_time"]})
    elif tool_name == "delete_project":
        if db.scalar(select(Task.id).where(Task.project_id == project.id).limit(1)):
            raise HTTPException(409, "Move or delete the goal's steps before deleting the goal.")
        consequences.append("The goal's stages will also be deleted.")
    elif tool_name in {"delete_task", "transfer_task", "add_subtask", "delete_subtask"}:
        task = task_service.get_task(db, args["task_id"], owner_id)
        fields.append({"label": "Step", "value": task.title})
        if tool_name == "delete_task":
            fields.append({"label": "Checklist items", "value": str(len(task.subtasks))})
            consequences.append("Linked Plan activities remain and lose their step link.")
        elif tool_name == "transfer_task":
            target = project_service.get_project(db, args["destination_project_id"], owner_id)
            fields.append({"label": "Destination goal", "value": target.name})
            if args.get("clear_stage"):
                destination_stage = None
            elif args.get("destination_stage_id"):
                destination_stage = next((item for item in target.stages if item.id == args["destination_stage_id"]), None)
            else:
                destination_stage_id = target.final_stage_id if task.completed else target.initial_stage_id
                destination_stage = next((item for item in target.stages if item.id == destination_stage_id), None)
            fields.append({"label": "Destination stage", "value": destination_stage.name if destination_stage else "No stage"})
        elif tool_name == "add_subtask":
            fields.append({"label": "Checklist item", "value": args["title"]})
        else:
            item = next((item for item in task.subtasks if item.id == args.get("subtask_id")), None)
            fields.append({"label": "Checklist item", "value": item.title if item else args.get("subtask_title", "")})
    elif tool_name == "add_project_stage":
        fields.append({"label": "Stage", "value": args["name"]})
        fields.append({"label": "Color", "value": args["color"]})
    elif tool_name == "reorder_project_stages":
        names = {item.id: item.name for item in project.stages}
        fields.append({"label": "New order", "value": " → ".join(names[item] for item in args["stage_ids"] if item in names)})
    elif tool_name == "delete_project_stage":
        stage = next(item for item in project.stages if item.id == args["stage_id"])
        plan = project_service.calculate_stage_deletion(
            project, stage.id, args.get("target_stage_id"), db
        )
        fields.append({"label": "Stage", "value": stage.name})
        if project.initial_stage_id == stage.id:
            next_initial = next(item for item in project.stages if item.id == plan["initial_stage_id"])
            fields.append({"label": "New initial stage", "value": next_initial.name})
        if project.final_stage_id == stage.id:
            next_final = next(item for item in project.stages if item.id == plan["final_stage_id"])
            fields.append({"label": "New final stage", "value": next_final.name})
            consequences.append("Step completion will be recalculated against the new final stage.")
        if plan["task_ids"]:
            target = next(item for item in project.stages if item.id == plan["target_stage_id"])
            fields.extend([
                {"label": "Steps moved", "value": str(len(plan["task_ids"]))},
                {"label": "Move steps to", "value": target.name},
            ])
            if project.final_stage_id != stage.id:
                consequences.append("Steps will retain completion based on the goal's final stage.")
    elif tool_name == "update_project":
        changes = project_service.calculate_project_stage_roles(project, args["changes"])
        for key, value in changes.items():
            if key in {"initial_stage_id", "final_stage_id"}:
                current_id = getattr(project, key)
                current = next(item for item in project.stages if item.id == current_id)
                updated = next(item for item in project.stages if item.id == value)
                label = "Initial stage" if key == "initial_stage_id" else "Final stage"
                fields.append({"label": label, "value": f"{current.name} → {updated.name}"})
            else:
                fields.append({"label": key.replace("_", " ").title(), "value": str(value)})
        if "final_stage_id" in changes:
            consequences.append("Step completion may be recalculated for the new final stage.")
    return {
        "title": titles.get(tool_name, tool_name.replace("_", " ").title()),
        "fields": fields,
        "consequences": consequences,
        "destructive": destructive,
    }


def prepare_action(db: Session, owner_id: str, tool_name: str, args: dict) -> dict:
    canonical = _canonical_arguments(db, owner_id, tool_name, args)
    # Reuse the service validation and response path, but always roll its
    # tentative writes back before persisting a review proposal.
    savepoint = db.begin_nested()
    try:
        result = run_action(db, owner_id, tool_name, canonical, commit=False)
        if isinstance(result, dict) and result.get("ok") is False:
            raise HTTPException(422, result.get("message", "This action is invalid."))
    finally:
        savepoint.rollback()
    now = datetime.now(timezone.utc)
    return {
        "tool_name": tool_name,
        "arguments": canonical,
        "snapshot": _snapshot(db, owner_id, tool_name, canonical),
        "preview": _preview(db, owner_id, tool_name, canonical),
        "expires_at": now + timedelta(seconds=900),
    }


def execute_action(db: Session, owner_id: str, prepared: dict) -> dict | list[dict]:
    project_service.lock_projects(
        db,
        owner_id,
        [value for value in (
            prepared["arguments"].get("project_id"),
            prepared["arguments"].get("destination_project_id"),
        ) if value],
    )
    if _snapshot(db, owner_id, prepared["tool_name"], prepared["arguments"]) != prepared["snapshot"]:
        raise HTTPException(409, "The goal or step changed after you reviewed this action. Ask Daylight to prepare it again.")
    result = run_action(db, owner_id, prepared["tool_name"], prepared["arguments"], commit=False)
    if isinstance(result, dict) and result.get("ok") is False:
        raise HTTPException(409, result.get("message", "The action can no longer be applied."))
    return result
