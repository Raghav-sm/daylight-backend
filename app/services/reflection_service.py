from datetime import date, datetime, timezone

from fastapi import HTTPException
from sqlalchemy import delete, select, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.models import DailyReflection
from app.schemas.reflection import DailyReflectionRead, ReflectionWrite


def _read(row: DailyReflection | None) -> DailyReflectionRead | None:
    if row is None:
        return None
    return DailyReflectionRead(
        id=row.id,
        date=row.reflection_date,
        word=row.word,
        paragraph=row.paragraph,
        person=row.person,
        curve=row.curve,
        markers=row.markers,
        revision=row.revision,
        created_at=row.created_at,
        updated_at=row.updated_at,
    )


def get_reflection(db: Session, owner_id: str, reflection_date: date) -> DailyReflectionRead | None:
    row = db.scalar(
        select(DailyReflection).where(
            DailyReflection.owner_id == owner_id,
            DailyReflection.reflection_date == reflection_date,
        )
    )
    return _read(row)


def _is_empty(payload: ReflectionWrite) -> bool:
    return not (payload.word or payload.paragraph or payload.person or payload.curve or payload.markers)


def save_reflection(db: Session, owner_id: str, reflection_date: date, payload: ReflectionWrite) -> DailyReflectionRead | None:
    row = db.scalar(
        select(DailyReflection).where(
            DailyReflection.owner_id == owner_id,
            DailyReflection.reflection_date == reflection_date,
        )
    )
    if row is None:
        if payload.expected_revision is not None:
            raise HTTPException(status_code=409, detail="Reflection changed elsewhere. Reload it before saving.")
        if _is_empty(payload):
            return None
        row = DailyReflection(
            owner_id=owner_id,
            reflection_date=reflection_date,
            word=payload.word,
            paragraph=payload.paragraph,
            person=payload.person,
            curve=[point.model_dump() for point in payload.curve],
            markers=[marker.model_dump() for marker in payload.markers],
            revision=1,
        )
        db.add(row)
        try:
            db.commit()
        except IntegrityError as error:
            db.rollback()
            raise HTTPException(status_code=409, detail="Reflection changed elsewhere. Reload it before saving.") from error
        db.refresh(row)
        return _read(row)

    if payload.expected_revision != row.revision:
        raise HTTPException(status_code=409, detail="Reflection changed elsewhere. Reload it before saving.")
    if _is_empty(payload):
        result = db.execute(
            delete(DailyReflection).where(
                DailyReflection.id == row.id,
                DailyReflection.owner_id == owner_id,
                DailyReflection.revision == payload.expected_revision,
            )
        )
        if result.rowcount != 1:
            db.rollback()
            raise HTTPException(status_code=409, detail="Reflection changed elsewhere. Reload it before saving.")
        db.commit()
        return None

    next_revision = row.revision + 1
    result = db.execute(
        update(DailyReflection)
        .where(
            DailyReflection.id == row.id,
            DailyReflection.owner_id == owner_id,
            DailyReflection.revision == payload.expected_revision,
        )
        .values(
            word=payload.word,
            paragraph=payload.paragraph,
            person=payload.person,
            curve=[point.model_dump() for point in payload.curve],
            markers=[marker.model_dump() for marker in payload.markers],
            revision=next_revision,
            updated_at=datetime.now(timezone.utc),
        )
    )
    if result.rowcount != 1:
        db.rollback()
        raise HTTPException(status_code=409, detail="Reflection changed elsewhere. Reload it before saving.")
    db.commit()
    row = db.scalar(select(DailyReflection).where(DailyReflection.id == row.id, DailyReflection.owner_id == owner_id))
    return _read(row)


def delete_reflection(db: Session, owner_id: str, reflection_date: date, expected_revision: int) -> None:
    result = db.execute(
        delete(DailyReflection).where(
            DailyReflection.owner_id == owner_id,
            DailyReflection.reflection_date == reflection_date,
            DailyReflection.revision == expected_revision,
        )
    )
    if result.rowcount != 1:
        raise HTTPException(status_code=409, detail="Reflection changed elsewhere. Reload it before deleting.")
    db.commit()
