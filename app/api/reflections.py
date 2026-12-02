from datetime import date

from fastapi import APIRouter, Depends, Query, Response
from sqlalchemy.orm import Session

from app.database import get_db
from app.models import AuthSession, User
from app.security.dependencies import get_current_user, require_csrf
from app.schemas.reflection import DailyReflectionRead, ReflectionWrite
from app.services import reflection_service

router = APIRouter(prefix="/reflections", tags=["reflections"])


@router.get("/{reflection_date}", response_model=DailyReflectionRead | None)
def get_reflection(
    reflection_date: date,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    return reflection_service.get_reflection(db, user.id, reflection_date)


@router.put("/{reflection_date}", response_model=DailyReflectionRead | None)
def save_reflection(
    reflection_date: date,
    payload: ReflectionWrite,
    user: User = Depends(get_current_user),
    _csrf: AuthSession = Depends(require_csrf),
    db: Session = Depends(get_db),
):
    return reflection_service.save_reflection(db, user.id, reflection_date, payload)


@router.delete("/{reflection_date}", status_code=204)
def delete_reflection(
    reflection_date: date,
    expected_revision: int = Query(alias="expected_revision", ge=1),
    user: User = Depends(get_current_user),
    _csrf: AuthSession = Depends(require_csrf),
    db: Session = Depends(get_db),
):
    reflection_service.delete_reflection(db, user.id, reflection_date, expected_revision)
    return Response(status_code=204)
