import re
from datetime import datetime

from pydantic import Field, SecretStr, field_validator

from app.schemas.base import APIModel

EMAIL_PATTERN = re.compile(r"^[^\s@]+@[^\s@]+\.[^\s@]+$")
PASSWORD_MIN_LENGTH = 12
PASSWORD_MAX_LENGTH = 128


class Credentials(APIModel):
    email: str = Field(min_length=3, max_length=254)
    password: str = Field(min_length=PASSWORD_MIN_LENGTH, max_length=PASSWORD_MAX_LENGTH)

    @field_validator("email")
    @classmethod
    def normalize_email(cls, value: str) -> str:
        normalized = value.strip().casefold()
        if not EMAIL_PATTERN.fullmatch(normalized):
            raise ValueError("Enter a valid email address")
        return normalized


class RegistrationCredentials(Credentials):
    name: str = Field(min_length=1, max_length=100)

    @field_validator("name")
    @classmethod
    def normalize_name(cls, value: str) -> str:
        normalized = " ".join(value.split())
        if not normalized:
            raise ValueError("Name cannot be blank")
        return normalized


class ProfileUpdate(APIModel):
    name: str = Field(min_length=1, max_length=100)

    @field_validator("name")
    @classmethod
    def normalize_name(cls, value: str) -> str:
        normalized = " ".join(value.split())
        if not normalized:
            raise ValueError("Name cannot be blank")
        return normalized


class PublicUser(APIModel):
    id: str
    name: str
    email: str
    created_at: datetime


class AuthResponse(APIModel):
    user: PublicUser
    csrf_token: str


class SetPassword(APIModel):
    new_password: SecretStr


class ChangePassword(SetPassword):
    current_password: SecretStr


class GoogleAuthStatus(APIModel):
    configured: bool
    linked: bool
    linked_email: str | None = None
    has_password: bool
    can_unlink: bool
    password_setup_ready: bool


class GoogleLinkStartResponse(APIModel):
    authorization_url: str
