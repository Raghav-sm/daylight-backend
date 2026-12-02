from fastapi import HTTPException
from sqlalchemy.orm import Session

from app.models import Project, Task
from app.schemas.task import TaskCreate, TaskUpdate
from app.services import project_service, task_service


def _matching_projects(db: Session, owner_id: str, name: str) -> list[Project]:
    wanted = name.strip().casefold()
    return [
        project
        for project in project_service.get_projects(db, owner_id)
        if project.name.casefold() == wanted
    ]


def _resolve_project(db: Session, owner_id: str, name: str) -> tuple[Project | None, dict | None]:
    matches = _matching_projects(db, owner_id, name)
    if len(matches) == 1:
        return matches[0], None
    if not matches:
        return None, {"ok": False, "message": f"No goal named '{name}' was found."}
    return None, {
        "ok": False,
        "message": "More than one goal has that name. Ask the user which one they mean.",
        "matches": [{"id": item.id, "name": item.name} for item in matches],
    }


def list_projects_action(db: Session, owner_id: str) -> list[dict]:
    summaries = project_service.get_project_summaries(db, owner_id)
    projects = {project.id: project for project in project_service.get_projects(db, owner_id)}
    return [
        {
            "id": summary.id,
            "name": summary.name,
            "taskCount": summary.task_count,
            "incompleteTaskCount": summary.incomplete_task_count,
            "stages": [stage.name for stage in projects[summary.id].stages],
        }
        for summary in summaries
    ]


def list_project_tasks_action(db: Session, owner_id: str, project_name: str) -> dict:
    project, error = _resolve_project(db, owner_id, project_name)
    if error:
        return error

    tasks = task_service.get_project_tasks(db, project.id, owner_id)
    return {
        "ok": True,
        "project": project.name,
        "tasks": [
            {
                "id": task.id,
                "title": task.title,
                "stage": task.stage.name if task.stage else None,
                "priority": task.priority,
                "completed": task.completed,
                "dueDate": task.due_date.isoformat() if task.due_date else None,
            }
            for task in tasks[:60]
        ],
        "truncated": len(tasks) > 60,
    }


def create_task_action(
    db: Session,
    owner_id: str,
    project_name: str,
    title: str,
    notes: str = "",
    priority: str = "none",
) -> dict:
    project, error = _resolve_project(db, owner_id, project_name)
    if error:
        return error

    try:
        task = task_service.create_task(
            db,
            project.id,
            owner_id,
            TaskCreate(title=title, notes=notes, priority=priority),
        )
    except HTTPException as error:
        return {"ok": False, "message": error.detail}

    return {
        "ok": True,
        "id": task.id,
        "title": task.title,
        "project": project.name,
        "stage": task.stage.name if task.stage else None,
        "priority": task.priority,
        "completed": task.completed,
    }


def move_task_action(
    db: Session,
    owner_id: str,
    project_name: str,
    task_title: str,
    stage_name: str,
    current_stage: str | None = None,
) -> dict:
    project, error = _resolve_project(db, owner_id, project_name)
    if error:
        return error

    task_matches = [
        task
        for task in task_service.get_project_tasks(db, project.id, owner_id)
        if task.title.casefold() == task_title.strip().casefold()
    ]
    if current_stage:
        task_matches = [
            task
            for task in task_matches
            if task.stage and task.stage.name.casefold() == current_stage.strip().casefold()
        ]
    if not task_matches:
        qualifier = f" in the '{current_stage}' stage" if current_stage else ""
        return {"ok": False, "message": f"No step titled '{task_title}'{qualifier} was found in {project.name}."}
    if len(task_matches) > 1:
        return {
            "ok": False,
            "message": "Several steps have that title. Ask the user to identify the step by its current stage or other detail.",
            "matches": [
                {"id": task.id, "title": task.title, "stage": task.stage.name if task.stage else None}
                for task in task_matches
            ],
        }

    stages = [stage for stage in project.stages if stage.name.casefold() == stage_name.strip().casefold()]
    if not stages:
        return {
            "ok": False,
            "message": f"No stage named '{stage_name}' exists in {project.name}.",
            "availableStages": [stage.name for stage in project.stages],
        }

    try:
        task = task_service.update_task(
            db,
            task_matches[0].id,
            owner_id,
            TaskUpdate(stage_id=stages[0].id),
        )
    except HTTPException as error:
        return {"ok": False, "message": error.detail}
    return {
        "ok": True,
        "id": task.id,
        "title": task.title,
        "project": project.name,
        "stage": task.stage.name if task.stage else None,
        "completed": task.completed,
    }


def _resolve_project_selector(db: Session, owner_id: str, args: dict) -> tuple[Project | None, dict | None]:
    project_id = args.get("project_id")
    project_name = args.get("project_name")
    if project_id:
        try:
            project = project_service.get_project(db, project_id, owner_id)
        except HTTPException:
            return None, {"ok": False, "message": "No goal matching that ID was found."}
        if project_name and project.name.casefold() != project_name.strip().casefold():
            return None, {"ok": False, "message": "The goal name and ID refer to different goals."}
        return project, None
    return _resolve_project(db, owner_id, project_name or "")


def _resolve_task(db: Session, owner_id: str, project: Project, args: dict) -> tuple[object | None, dict | None]:
    matches = task_service.get_project_tasks(db, project.id, owner_id)
    task_id = args.get("task_id")
    title = args.get("task_title")
    current_stage = args.get("current_stage")
    if task_id:
        task = next((item for item in matches if item.id == task_id), None)
        if task is None:
            return None, {"ok": False, "message": "No step matching that ID was found in this goal."}
        if title and task.title.casefold() != title.strip().casefold():
            return None, {"ok": False, "message": "The step title and ID refer to different steps."}
        if current_stage and (task.stage is None or task.stage.name.casefold() != current_stage.strip().casefold()):
            return None, {"ok": False, "message": "The step is not in that stage."}
        return task, None
    wanted = (title or "").strip().casefold()
    candidates = [item for item in matches if item.title.casefold() == wanted]
    if current_stage:
        candidates = [item for item in candidates if item.stage and item.stage.name.casefold() == current_stage.strip().casefold()]
    if len(candidates) == 1:
        return candidates[0], None
    if not candidates:
        return None, {"ok": False, "message": f"No step titled '{title}' was found in {project.name}."}
    return None, {
        "ok": False,
        "message": "Several steps match. Ask which one the user means.",
        "matches": [{"id": item.id, "title": item.title, "stage": item.stage.name if item.stage else None} for item in candidates],
    }


def _resolve_stage(project: Project, stage_id: str | None, stage_name: str | None) -> tuple[object | None, dict | None]:
    if stage_id:
        stage = next((item for item in project.stages if item.id == stage_id), None)
        if stage is None:
            return None, {"ok": False, "message": "That stage does not belong to this goal."}
        if stage_name and stage.name.casefold() != stage_name.strip().casefold():
            return None, {"ok": False, "message": "The stage name and ID refer to different stages."}
        return stage, None
    if not stage_name:
        return None, {"ok": False, "message": "Provide a stage name or ID."}
    matches = [item for item in project.stages if item.name.casefold() == stage_name.strip().casefold()]
    if len(matches) == 1:
        return matches[0], None
    return None, {"ok": False, "message": f"No unique stage named '{stage_name}' exists in {project.name}."}


def _project_dict(project: Project) -> dict:
    return {
        "ok": True,
        "id": project.id,
        "name": project.name,
        "color": project.color,
        "initialStageId": project.initial_stage_id,
        "finalStageId": project.final_stage_id,
        "stages": [{"id": stage.id, "name": stage.name, "color": stage.color} for stage in project.stages],
    }


def _task_dict(task, project: Project) -> dict:
    return {
        "ok": True, "id": task.id, "title": task.title, "projectId": project.id, "project": project.name,
        "notes": task.notes, "dueDate": task.due_date.isoformat() if task.due_date else None,
        "dueTime": task.due_time.isoformat() if task.due_time else None, "priority": task.priority,
        "completed": task.completed, "stageId": task.stage_id, "stage": task.stage.name if task.stage else None,
        "subtasks": [{"id": item.id, "title": item.title, "completed": item.completed} for item in task.subtasks],
    }


def run_action(db: Session, owner_id: str, tool_name: str, arguments: dict, *, commit: bool = True) -> dict | list[dict]:
    from app.assistant.tool_inputs import TOOL_INPUTS
    from app.schemas.project import ProjectCreate, ProjectUpdate, StageCreate
    from app.schemas.task import TaskCreate, TaskUpdate
    from pydantic import ValidationError

    if tool_name not in TOOL_INPUTS:
        return {"ok": False, "message": f"Unknown action '{tool_name}'."}
    try:
        args = TOOL_INPUTS[tool_name].model_validate(arguments).model_dump(mode="python", exclude_unset=True)
    except ValidationError as error:
        return {"ok": False, "message": str(error.errors(include_input=False))}
    try:
        if tool_name == "list_projects":
            return list_projects_action(db, owner_id)
        if tool_name == "get_project":
            project, error = _resolve_project_selector(db, owner_id, args)
            if error:
                return error
            return {
                **_project_dict(project),
                "taskCount": db.query(Task).filter(Task.project_id == project.id).count(),
                "incompleteTaskCount": db.query(Task).filter(
                    Task.project_id == project.id, Task.completed.is_(False)
                ).count(),
            }
        if tool_name == "create_project":
            project = project_service.create_project(db, ProjectCreate(name=args["name"], color=args.get("color", "blue")), owner_id, commit=commit)
            return _project_dict(project)
        if tool_name == "update_project":
            project, error = _resolve_project_selector(db, owner_id, args)
            if error:
                return error
            changes = args.get("changes", {})
            allowed = {"name", "color", "initial_stage_id", "final_stage_id"}
            if not changes or set(changes) - allowed or any(value is None for value in changes.values()):
                return {"ok": False, "message": "Provide valid non-null goal fields to update."}
            project = project_service.update_project(db, project.id, ProjectUpdate(**changes), owner_id, commit=commit)
            return _project_dict(project)
        if tool_name == "delete_project":
            project, error = _resolve_project_selector(db, owner_id, args)
            if error:
                return error
            project_name = project.name
            project_service.delete_project(db, project.id, owner_id, commit=commit)
            return {"ok": True, "message": f"Deleted the empty goal '{project_name}'."}
        if tool_name == "list_project_tasks":
            project, error = _resolve_project_selector(db, owner_id, args)
            if error:
                return error
            return list_project_tasks_action(db, owner_id, project.name)
        if tool_name == "get_task":
            project, error = _resolve_project_selector(db, owner_id, args)
            if error:
                return error
            task, error = _resolve_task(db, owner_id, project, args)
            return error or _task_dict(task, project)
        if tool_name == "create_task":
            project, error = _resolve_project_selector(db, owner_id, args)
            if error:
                return error
            stage = None
            if args.get("stage_id") or args.get("stage_name"):
                stage, error = _resolve_stage(project, args.get("stage_id"), args.get("stage_name"))
                if error:
                    return error
            fields = {key: value for key, value in args.items() if key in {"title", "notes", "due_date", "due_time", "priority"}}
            if stage:
                fields["stage_id"] = stage.id
            elif args.get("clear_stage"):
                fields["stage_id"] = None
            task = task_service.create_task(db, project.id, owner_id, TaskCreate(**fields), commit=commit)
            return _task_dict(task, project)
        if tool_name == "move_task":
            project, error = _resolve_project_selector(db, owner_id, args)
            if error:
                return error
            task, error = _resolve_task(db, owner_id, project, args)
            if error:
                return error
            stage, error = _resolve_stage(project, None, args["stage_name"])
            if error:
                return error
            task = task_service.update_task(db, task.id, owner_id, TaskUpdate(stage_id=stage.id), commit=commit)
            return _task_dict(task, project)
        if tool_name == "transfer_task":
            source, error = _resolve_project_selector(db, owner_id, args)
            if error:
                return error
            task, error = _resolve_task(db, owner_id, source, args)
            if error:
                return error
            destination_args = {
                "project_id": args.get("destination_project_id"),
                "project_name": args.get("destination_project_name"),
            }
            destination, error = _resolve_project_selector(db, owner_id, destination_args)
            if error:
                return error
            fields = {"project_id": destination.id}
            if args.get("destination_stage_id") or args.get("destination_stage_name"):
                stage, error = _resolve_stage(destination, args.get("destination_stage_id"), args.get("destination_stage_name"))
                if error:
                    return error
                fields["stage_id"] = stage.id
            elif args.get("clear_stage"):
                fields["stage_id"] = None
            task = task_service.update_task(db, task.id, owner_id, TaskUpdate(**fields), commit=commit)
            return _task_dict(task, destination)
        if tool_name == "update_task":
            project, error = _resolve_project_selector(db, owner_id, args)
            if error:
                return error
            task, error = _resolve_task(db, owner_id, project, args)
            if error:
                return error
            changes = args.get("changes", {})
            allowed = {"title", "notes", "priority", "completed", "due_date", "due_time"}
            if not changes or set(changes) - allowed:
                return {"ok": False, "message": "Provide valid step fields to update. Goal, stage, and checklist changes use separate actions."}
            task = task_service.update_task(db, task.id, owner_id, TaskUpdate(**changes), commit=commit)
            return _task_dict(task, project)
        if tool_name == "delete_task":
            project, error = _resolve_project_selector(db, owner_id, args)
            if error:
                return error
            task, error = _resolve_task(db, owner_id, project, args)
            if error:
                return error
            title, checklist_count = task.title, len(task.subtasks)
            task_service.delete_task(db, task.id, owner_id, commit=commit)
            return {"ok": True, "message": f"Deleted '{title}' and {checklist_count} checklist items."}
        if tool_name == "add_project_stage":
            project, error = _resolve_project_selector(db, owner_id, args)
            if error:
                return error
            stage = project_service.add_project_stage(db, project.id, StageCreate(name=args["name"], color=args["color"]), owner_id, commit=commit)
            return {"ok": True, "id": stage.id, "name": stage.name, "project": project.name}
        if tool_name == "reorder_project_stages":
            project, error = _resolve_project_selector(db, owner_id, args)
            if error:
                return error
            project = project_service.reorder_project_stages(db, project.id, args["stage_ids"], owner_id, commit=commit)
            return _project_dict(project)
        if tool_name == "delete_project_stage":
            project, error = _resolve_project_selector(db, owner_id, args)
            if error:
                return error
            stage, error = _resolve_stage(project, args.get("stage_id"), args.get("stage_name"))
            if error:
                return error
            target = None
            if args.get("target_stage_id") or args.get("target_stage_name"):
                target, error = _resolve_stage(project, args.get("target_stage_id"), args.get("target_stage_name"))
                if error:
                    return error
            task_count = db.query(Task).filter(Task.stage_id == stage.id).count()
            project_service.delete_project_stage(db, project.id, stage.id, target.id if target else None, owner_id, commit=commit)
            return {"ok": True, "message": f"Deleted stage '{stage.name}' and moved {task_count} steps."}
        if tool_name in {"add_subtask", "update_subtask", "delete_subtask"}:
            project, error = _resolve_project_selector(db, owner_id, args)
            if error:
                return error
            task, error = _resolve_task(db, owner_id, project, args)
            if error:
                return error
            items = [{"id": item.id, "title": item.title, "completed": item.completed} for item in task.subtasks]
            item_id = args.get("subtask_id")
            item_title = args.get("subtask_title")
            matches = [item for item in items if (item["id"] == item_id if item_id else item["title"].casefold() == item_title.strip().casefold())]
            if tool_name == "add_subtask":
                items.append({"title": args["title"], "completed": False})
            elif item_id and item_title and len(matches) == 1 and matches[0]["title"].casefold() != item_title.strip().casefold():
                return {"ok": False, "message": "The checklist item title and ID refer to different items."}
            elif len(matches) != 1:
                return {"ok": False, "message": "No unique checklist item matched. Ask the user to identify it.", "matches": matches}
            elif tool_name == "update_subtask":
                for item in items:
                    if item["id"] == matches[0]["id"]:
                        if args.get("title") is not None:
                            item["title"] = args["title"]
                        if args.get("completed") is not None:
                            item["completed"] = args["completed"]
            else:
                items = [item for item in items if item["id"] != matches[0]["id"]]
            task = task_service.update_task(db, task.id, owner_id, TaskUpdate(subtasks=items), commit=commit)
            return _task_dict(task, project)
    except HTTPException as error:
        return {"ok": False, "message": str(error.detail)}
    return {"ok": False, "message": f"Action '{tool_name}' was not implemented."}
