from datetime import datetime, timedelta, timezone
import secrets

from fastapi import HTTPException
from sqlalchemy import delete, select, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.config import SESSION_MAX_AGE_SECONDS
from app.models import AuthSession, User
from app.schemas.auth import (
    PASSWORD_MAX_LENGTH,
    PASSWORD_MIN_LENGTH,
    Credentials,
    ProfileUpdate,
    RegistrationCredentials,
)
from app.security.dependencies import digest_token
from app.security.passwords import hash_password, verify_password

_DUMMY_PASSWORD_HASH = hash_password(secrets.token_urlsafe(32))


def _create_session(db: Session, user: User) -> tuple[AuthSession, str, str]:
    raw_token = secrets.token_urlsafe(32) 
    csrf_token = secrets.token_urlsafe(32)
    now = datetime.now(timezone.utc)
    auth_session = AuthSession(
        user_id=user.id,
        token_hash=digest_token(raw_token),
        csrf_token=csrf_token,
        created_at=now,
        expires_at=now + timedelta(seconds=SESSION_MAX_AGE_SECONDS),
    )
    db.add(auth_session)
    return auth_session, raw_token, csrf_token


def register(db: Session, credentials: RegistrationCredentials) -> tuple[User, str, str]:
    user = User(
        name=credentials.name,
        email=credentials.email,
        password_hash=hash_password(credentials.password),
    )
    db.add(user)
    try:
        db.flush()
    except IntegrityError:
        db.rollback()
        raise HTTPException(status_code=409, detail="An account with that email already exists") from None
    _, raw_token, csrf_token = _create_session(db, user)
    db.commit()
    db.refresh(user)
    return user, raw_token, csrf_token


def login(db: Session, credentials: Credentials) -> tuple[User, str, str]:
    user = db.scalar(select(User).where(User.email == credentials.email))
    password_hash = user.password_hash if user is not None else None
    password_matches = verify_password(credentials.password, password_hash or _DUMMY_PASSWORD_HASH)
    if user is None or not password_hash or not password_matches:
        raise HTTPException(status_code=401, detail="Email or password is incorrect")
    _, raw_token, csrf_token = _create_session(db, user)
    db.commit()
    return user, raw_token, csrf_token


def _write_password(db: Session, user: User, new_password: str, *, previous_hash: str | None) -> None:
    if not PASSWORD_MIN_LENGTH <= len(new_password) <= PASSWORD_MAX_LENGTH:
        raise HTTPException(422, f"Use {PASSWORD_MIN_LENGTH} to {PASSWORD_MAX_LENGTH} characters for your new password.")
    result = db.execute(
        update(User)
        .where(User.id == user.id, User.password_hash == previous_hash)
        .values(password_hash=hash_password(new_password))
    )
    if result.rowcount != 1:
        raise HTTPException(409, "Your password was updated in another request. Refresh Account and try again.")


def set_first_password(db: Session, user: User, new_password: str) -> None:
    if user.password_hash is not None:
        raise HTTPException(409, "You already have a password. Use Change password instead.")
    _write_password(db, user, new_password, previous_hash=None)


def change_password(db: Session, user: User, current_password: str, new_password: str) -> tuple[str, str]:
    previous_hash = user.password_hash
    if previous_hash is None:
        raise HTTPException(409, "Set a password in Account first.")
    if len(current_password) > PASSWORD_MAX_LENGTH or not verify_password(current_password, previous_hash):
        raise HTTPException(400, "Current password is incorrect.")
    _write_password(db, user, new_password, previous_hash=previous_hash)
    db.execute(delete(AuthSession).where(AuthSession.user_id == user.id))
    _, raw_token, csrf_token = _create_session(db, user)
    db.commit()
    return raw_token, csrf_token


def update_profile(db: Session, user: User, changes: ProfileUpdate) -> User:
    user.name = changes.name
    db.commit()
    db.refresh(user)
    return user


def logout(db: Session, auth_session: AuthSession) -> None:
    db.delete(auth_session)
    db.commit()
