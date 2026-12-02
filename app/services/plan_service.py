from datetime import date, datetime, time, timedelta, timezone
from zoneinfo import ZoneInfo

from fastapi import HTTPException
from sqlalchemy import delete, select, update
from sqlalchemy.orm import Session, joinedload

from app.models import PlanActivity, Project, Task
from app.schemas.plan import (
    PlanActivityCreate,
    PlanActivityRead,
    PlanActivityUpdate,
    PlanDaySummary,
    PlanSummaryRead,
    PlanWeekSummary,
)


def _activity_end_in_zone(day: date, end_minute: int, zone_name: str) -> datetime:
    zone = ZoneInfo(zone_name)
    return datetime.combine(day, time(end_minute // 60, end_minute % 60), tzinfo=zone)


def _activity_read(db: Session, row: PlanActivity) -> PlanActivityRead:
    link = None
    if row.task_id:
        task = row.task or db.get(Task, row.task_id)
        if task is not None:
            project = task.project or db.get(Project, task.project_id)
            if project is not None:
                link = {
                    "projectId": project.id,
                    "taskId": task.id,
                    "goalName": project.name,
                    "stepTitle": task.title,
                }
    return PlanActivityRead(
        id=row.id,
        date=row.plan_date,
        title=row.title,
        start_minute=row.start_minute,
        end_minute=row.end_minute,
        time_zone=row.time_zone,
        note=row.note,
        review=row.review,
        revision=row.revision,
        created_at=row.created_at,
        updated_at=row.updated_at,
        link=link,
    )


def _owned_task(db: Session, owner_id: str, project_id: str, task_id: str) -> Task:
    task = db.scalar(
        select(Task)
        .join(Project, Project.id == Task.project_id)
        .where(Task.id == task_id, Task.project_id == project_id, Project.owner_id == owner_id)
    )
    if task is None:
        raise HTTPException(status_code=422, detail="Choose a Step in one of your Goals")
    return task


def _get_owned_activity(db: Session, activity_id: str, owner_id: str) -> PlanActivity:
    row = db.scalar(
        select(PlanActivity)
        .options(joinedload(PlanActivity.task).joinedload(Task.project))
        .where(PlanActivity.id == activity_id, PlanActivity.owner_id == owner_id)
    )
    if row is None:
        raise HTTPException(status_code=404, detail="Activity not found")
    return row


def get_activities(db: Session, owner_id: str, start: date, end: date) -> list[PlanActivityRead]:
    if end < start or (end - start).days > 30:
        raise HTTPException(status_code=422, detail="Date range must be between 1 and 31 days")
    rows = db.scalars(
        select(PlanActivity)
        .options(joinedload(PlanActivity.task).joinedload(Task.project))
        .where(PlanActivity.owner_id == owner_id, PlanActivity.plan_date >= start, PlanActivity.plan_date <= end)
        .order_by(PlanActivity.plan_date, PlanActivity.start_minute, PlanActivity.id)
    ).all()
    return [_activity_read(db, row) for row in rows]


def create_activity(db: Session, owner_id: str, payload: PlanActivityCreate) -> PlanActivityRead:
    task_id = None
    if payload.link is not None:
        task = _owned_task(db, owner_id, payload.link.project_id, payload.link.task_id)
        task_id = task.id
    row = PlanActivity(
        owner_id=owner_id,
        plan_date=payload.date,
        title=payload.title,
        start_minute=payload.start_minute,
        end_minute=payload.end_minute,
        time_zone=payload.time_zone,
        note=payload.note,
        task_id=task_id,
        review="unreviewed",
    )
    db.add(row)
    db.commit()
    db.refresh(row)
    row = _get_owned_activity(db, row.id, owner_id)
    return _activity_read(db, row)


def update_activity(db: Session, owner_id: str, activity_id: str, payload: PlanActivityUpdate) -> PlanActivityRead:
    row = _get_owned_activity(db, activity_id, owner_id)
    if row.revision != payload.expected_revision:
        raise HTTPException(status_code=409, detail="Activity changed elsewhere. Reload it before saving.")

    fields = payload.model_dump(exclude_unset=True, exclude={"expected_revision"})
    next_start = fields.get("start_minute", row.start_minute)
    next_end = fields.get("end_minute", row.end_minute)
    next_zone = fields.get("time_zone", row.time_zone)
    if next_end <= next_start:
        raise HTTPException(status_code=422, detail="endMinute must be greater than startMinute")
    if "link" in payload.model_fields_set:
        link = payload.link
        task_id = None if link is None else _owned_task(db, owner_id, link.project_id, link.task_id).id
        fields["task_id"] = task_id
        fields.pop("link", None)
    if row.review != "unreviewed" and _activity_end_in_zone(row.plan_date, next_end, next_zone) > datetime.now(ZoneInfo(next_zone)):
        fields["review"] = "unreviewed"
    fields["revision"] = row.revision + 1
    fields["updated_at"] = datetime.now(timezone.utc)
    result = db.execute(
        update(PlanActivity)
        .where(
            PlanActivity.id == activity_id,
            PlanActivity.owner_id == owner_id,
            PlanActivity.revision == payload.expected_revision,
        )
        .values(**fields)
    )
    if result.rowcount != 1:
        db.rollback()
        raise HTTPException(status_code=409, detail="Activity changed elsewhere. Reload it before saving.")
    db.commit()
    return _activity_read(db, _get_owned_activity(db, activity_id, owner_id))


def review_activity(db: Session, owner_id: str, activity_id: str, review: str, expected_revision: int) -> PlanActivityRead:
    row = _get_owned_activity(db, activity_id, owner_id)
    if row.revision != expected_revision:
        raise HTTPException(status_code=409, detail="Activity changed elsewhere. Reload it before reviewing.")
    if _activity_end_in_zone(row.plan_date, row.end_minute, row.time_zone) > datetime.now(ZoneInfo(row.time_zone)):
        raise HTTPException(status_code=409, detail="This activity cannot be reviewed before its end time")
    result = db.execute(
        update(PlanActivity)
        .where(
            PlanActivity.id == activity_id,
            PlanActivity.owner_id == owner_id,
            PlanActivity.revision == expected_revision,
        )
        .values(review=review, revision=expected_revision + 1, updated_at=datetime.now(timezone.utc))
    )
    if result.rowcount != 1:
        db.rollback()
        raise HTTPException(status_code=409, detail="Activity changed elsewhere. Reload it before reviewing.")
    db.commit()
    return _activity_read(db, _get_owned_activity(db, activity_id, owner_id))


def delete_activity(db: Session, owner_id: str, activity_id: str) -> None:
    result = db.execute(delete(PlanActivity).where(PlanActivity.id == activity_id, PlanActivity.owner_id == owner_id))
    if result.rowcount != 1:
        raise HTTPException(status_code=404, detail="Activity not found")
    db.commit()


def get_week_summary(db: Session, owner_id: str, week_start: date, time_zone: str) -> PlanSummaryRead:
    if week_start.weekday() != 0:
        raise HTTPException(status_code=422, detail="weekStart must be a Monday")
    zone = ZoneInfo(time_zone)
    today = datetime.now(zone).date()
    week_end = week_start + timedelta(days=6)
    rows = db.scalars(
        select(PlanActivity).where(
            PlanActivity.owner_id == owner_id,
            PlanActivity.plan_date >= week_start,
            PlanActivity.plan_date <= week_end,
        )
    ).all()
    by_date: dict[date, list[PlanActivity]] = {}
    for row in rows:
        by_date.setdefault(row.plan_date, []).append(row)

    days: list[PlanDaySummary] = []
    final_done = 0
    final_total = 0
    for offset in range(7):
        day = week_start + timedelta(days=offset)
        activities = by_date.get(day, [])
        total = len(activities)
        done = sum(activity.review == "done" for activity in activities)
        if day < today:
            eligible = total
            percentage = round(done / total * 100) if total else None
            final_done += done
            final_total += total
            is_final = True
        elif day == today:
            eligible = sum(
                _activity_end_in_zone(activity.plan_date, activity.end_minute, activity.time_zone) <= datetime.now(zone)
                for activity in activities
            )
            elapsed_done = sum(
                activity.review == "done"
                and _activity_end_in_zone(activity.plan_date, activity.end_minute, activity.time_zone) <= datetime.now(zone)
                for activity in activities
            )
            done = elapsed_done
            percentage = round(done / eligible * 100) if eligible else None
            is_final = False
        else:
            eligible = 0
            done = 0
            percentage = None
            is_final = False
        days.append(PlanDaySummary(date=day, total=total, done=done, eligible=eligible, percentage=percentage, is_final=is_final))

    weekly_percentage = round(final_done / final_total * 100) if final_total else None
    return PlanSummaryRead(
        days=days,
        week=PlanWeekSummary(done=final_done, eligible=final_total, percentage=weekly_percentage),
    )
