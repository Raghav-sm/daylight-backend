from datetime import date

from fastapi import APIRouter, Depends, Query, Response
from sqlalchemy.orm import Session

from app.database import get_db
from app.models import AuthSession, User
from app.security.dependencies import get_current_user, require_csrf
from app.schemas.plan import (
    PlanActivityCreate,
    PlanActivityRead,
    PlanActivityUpdate,
    PlanReviewUpdate,
    PlanSummaryRead,
)
from app.services import plan_service

router = APIRouter(prefix="/plan", tags=["plan"])


@router.get("/activities", response_model=list[PlanActivityRead])
def get_activities(
    start: date,
    end: date,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    return plan_service.get_activities(db, user.id, start, end)


@router.post("/activities", status_code=201, response_model=PlanActivityRead)
def create_activity(
    payload: PlanActivityCreate,
    user: User = Depends(get_current_user),
    _csrf: AuthSession = Depends(require_csrf),
    db: Session = Depends(get_db),
):
    return plan_service.create_activity(db, user.id, payload)


@router.patch("/activities/{activity_id}", response_model=PlanActivityRead)
def update_activity(
    activity_id: str,
    payload: PlanActivityUpdate,
    user: User = Depends(get_current_user),
    _csrf: AuthSession = Depends(require_csrf),
    db: Session = Depends(get_db),
):
    return plan_service.update_activity(db, user.id, activity_id, payload)


@router.patch("/activities/{activity_id}/review", response_model=PlanActivityRead)
def review_activity(
    activity_id: str,
    payload: PlanReviewUpdate,
    user: User = Depends(get_current_user),
    _csrf: AuthSession = Depends(require_csrf),
    db: Session = Depends(get_db),
):
    return plan_service.review_activity(
        db, user.id, activity_id, payload.review, payload.expected_revision
    )


@router.delete("/activities/{activity_id}", status_code=204)
def delete_activity(
    activity_id: str,
    user: User = Depends(get_current_user),
    _csrf: AuthSession = Depends(require_csrf),
    db: Session = Depends(get_db),
):
    plan_service.delete_activity(db, user.id, activity_id)
    return Response(status_code=204)


@router.get("/summary", response_model=PlanSummaryRead)
def get_summary(
    week_start: date = Query(alias="weekStart"),
    time_zone: str = Query(alias="timeZone", min_length=1, max_length=64),
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    return plan_service.get_week_summary(db, user.id, week_start, time_zone)
