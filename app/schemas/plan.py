from datetime import date, datetime
from typing import Literal
from uuid import UUID
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from pydantic import Field, field_validator, model_validator

from app.schemas.base import APIModel

ReviewState = Literal["unreviewed", "done", "not-done"]


class PlanLinkInput(APIModel):
    project_id: str
    task_id: str

    @field_validator("project_id", "task_id")
    @classmethod
    def validate_uuid(cls, value: str) -> str:
        try:
            return str(UUID(value))
        except ValueError as error:
            raise ValueError("Must be a valid UUID") from error


class PlanActivityCreate(APIModel):
    date: date
    title: str = Field(min_length=1, max_length=90)
    start_minute: int = Field(ge=0, le=1438)
    end_minute: int = Field(ge=1, le=1439)
    time_zone: str = Field(min_length=1, max_length=64)
    note: str = Field(default="", max_length=1000)
    link: PlanLinkInput | None = None

    @field_validator("title")
    @classmethod
    def clean_title(cls, value: str) -> str:
        result = value.strip()
        if not result:
            raise ValueError("title cannot be blank")
        return result

    @field_validator("time_zone")
    @classmethod
    def validate_timezone(cls, value: str) -> str:
        try:
            ZoneInfo(value)
        except ZoneInfoNotFoundError as error:
            raise ValueError("timeZone must be a valid IANA time zone") from error
        return value

    @model_validator(mode="after")
    def validate_times(self):
        if self.end_minute <= self.start_minute:
            raise ValueError("endMinute must be greater than startMinute")
        return self


class PlanActivityUpdate(APIModel):
    expected_revision: int = Field(ge=1)
    title: str | None = Field(default=None, min_length=1, max_length=90)
    start_minute: int | None = Field(default=None, ge=0, le=1438)
    end_minute: int | None = Field(default=None, ge=1, le=1439)
    time_zone: str | None = Field(default=None, min_length=1, max_length=64)
    note: str | None = Field(default=None, max_length=1000)
    link: PlanLinkInput | None = None

    @field_validator("title")
    @classmethod
    def clean_title(cls, value: str | None) -> str | None:
        if value is None:
            return value
        result = value.strip()
        if not result:
            raise ValueError("title cannot be blank")
        return result

    @field_validator("time_zone")
    @classmethod
    def validate_timezone(cls, value: str | None) -> str | None:
        if value is None:
            return value
        try:
            ZoneInfo(value)
        except ZoneInfoNotFoundError as error:
            raise ValueError("timeZone must be a valid IANA time zone") from error
        return value

    @model_validator(mode="after")
    def reject_null_for_non_nullable_fields(self):
        for field_name in ("title", "start_minute", "end_minute", "time_zone", "note"):
            if field_name in self.model_fields_set and getattr(self, field_name) is None:
                raise ValueError(f"{field_name} cannot be null")
        if self.start_minute is not None and self.end_minute is not None and self.end_minute <= self.start_minute:
            raise ValueError("endMinute must be greater than startMinute")
        return self


class PlanReviewUpdate(APIModel):
    review: Literal["done", "not-done"]
    expected_revision: int = Field(ge=1)


class PlanActivityRead(APIModel):
    id: str
    date: date
    title: str
    start_minute: int
    end_minute: int
    time_zone: str
    note: str
    review: ReviewState
    revision: int
    created_at: datetime
    updated_at: datetime
    link: dict[str, str] | None


class PlanDaySummary(APIModel):
    date: date
    total: int
    done: int
    eligible: int
    percentage: int | None
    is_final: bool


class PlanWeekSummary(APIModel):
    done: int
    eligible: int
    percentage: int | None


class PlanSummaryRead(APIModel):
    days: list[PlanDaySummary]
    week: PlanWeekSummary


class ImportPlanActivity(APIModel):
    id: str
    date: date
    title: str = Field(min_length=1, max_length=90)
    start_minute: int = Field(ge=0, le=1438)
    end_minute: int = Field(ge=1, le=1439)
    note: str = Field(default="", max_length=1000)
    link: PlanLinkInput | None = None
    review: ReviewState

    @field_validator("id")
    @classmethod
    def validate_id(cls, value: str) -> str:
        return str(UUID(value))

    @field_validator("title")
    @classmethod
    def clean_title(cls, value: str) -> str:
        result = value.strip()
        if not result:
            raise ValueError("title cannot be blank")
        return result

    @model_validator(mode="after")
    def validate_times(self):
        if self.end_minute <= self.start_minute:
            raise ValueError("endMinute must be greater than startMinute")
        return self


