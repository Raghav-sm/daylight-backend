from datetime import datetime
from uuid import UUID
from zoneinfo import ZoneInfo

from fastapi import HTTPException
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models import DailyReflection, PlanActivity, Project, Task
from app.schemas.daily_experience_import import DailyExperienceImport, DailyExperienceImportReport


def _has_reflection_content(reflection) -> bool:
    return bool(reflection.word or reflection.paragraph or reflection.person or reflection.curve or reflection.markers)


def import_daily_experience(
    db: Session, owner_id: str, payload: DailyExperienceImport
) -> DailyExperienceImportReport:
    """Import one bounded, retry-safe batch without overwriting server data."""
    counts = {
        "activities_imported": 0,
        "activities_skipped": 0,
        "reflections_imported": 0,
        "reflections_skipped": 0,
        "links_removed": 0,
    }
    zone = ZoneInfo(payload.time_zone)

    try:
        for incoming in payload.activities:
            existing = db.get(PlanActivity, incoming.id)
            if existing is not None:
                if existing.owner_id != owner_id:
                    raise HTTPException(status_code=409, detail="An imported activity ID belongs to another account")
                counts["activities_skipped"] += 1
                continue

            task_id = None
            if incoming.link is not None:
                task = db.scalar(
                    select(Task)
                    .join(Project, Project.id == Task.project_id)
                    .where(
                        Task.id == incoming.link.task_id,
                        Task.project_id == incoming.link.project_id,
                        Project.owner_id == owner_id,
                    )
                )
                if task is None:
                    counts["links_removed"] += 1
                else:
                    task_id = task.id

            review = incoming.review
            end_at = datetime.combine(incoming.date, datetime.min.time(), tzinfo=zone).replace(
                hour=incoming.end_minute // 60,
                minute=incoming.end_minute % 60,
            )
            if review != "unreviewed" and end_at > datetime.now(zone):
                review = "unreviewed"

            db.add(
                PlanActivity(
                    id=str(UUID(incoming.id)),
                    owner_id=owner_id,
                    plan_date=incoming.date,
                    title=incoming.title,
                    start_minute=incoming.start_minute,
                    end_minute=incoming.end_minute,
                    time_zone=payload.time_zone,
                    note=incoming.note,
                    task_id=task_id,
                    review=review,
                    revision=1,
                )
            )
            counts["activities_imported"] += 1

        for incoming in payload.reflections:
            existing_for_date = db.scalar(
                select(DailyReflection).where(
                    DailyReflection.owner_id == owner_id,
                    DailyReflection.reflection_date == incoming.date,
                )
            )
            if existing_for_date is not None:
                counts["reflections_skipped"] += 1
                continue

            imported_id = str(UUID(incoming.id)) if incoming.id else None
            if imported_id:
                existing_by_id = db.get(DailyReflection, imported_id)
                if existing_by_id is not None:
                    if existing_by_id.owner_id != owner_id:
                        raise HTTPException(status_code=409, detail="An imported reflection ID belongs to another account")
                    counts["reflections_skipped"] += 1
                    continue

            if not _has_reflection_content(incoming):
                counts["reflections_skipped"] += 1
                continue

            db.add(
                DailyReflection(
                    id=imported_id,
                    owner_id=owner_id,
                    reflection_date=incoming.date,
                    word=incoming.word,
                    paragraph=incoming.paragraph,
                    person=incoming.person,
                    curve=[point.model_dump() for point in incoming.curve],
                    markers=[marker.model_dump() for marker in incoming.markers],
                    revision=1,
                )
            )
            counts["reflections_imported"] += 1

        db.commit()
    except Exception:
        db.rollback()
        raise

    return DailyExperienceImportReport(**counts)
