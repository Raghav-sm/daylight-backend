from fastapi import APIRouter, Depends, HTTPException, Request
from sqlalchemy.orm import Session

from app.database import get_db
from app.models import AuthSession, User
from app.security.dependencies import get_current_user, require_csrf
from app.schemas.daily_experience_import import DailyExperienceImport, DailyExperienceImportReport
from app.services.daily_experience_import_service import import_daily_experience

router = APIRouter(prefix="/daily-experience", tags=["daily-experience"])


@router.post("/import", response_model=DailyExperienceImportReport)
async def import_legacy_entries(
    payload: DailyExperienceImport,
    request: Request,
    user: User = Depends(get_current_user),
    _csrf: AuthSession = Depends(require_csrf),
    db: Session = Depends(get_db),
):
    body = await request.body()
    if len(body) > 1_000_000:
        raise HTTPException(status_code=413, detail="Import batch is too large")
    return import_daily_experience(db, user.id, payload)
