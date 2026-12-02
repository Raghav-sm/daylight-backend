from typing import Literal
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from pydantic import Field, field_validator, model_validator

from app.schemas.base import APIModel
from app.schemas.plan import ImportPlanActivity
from app.schemas.reflection import ImportDailyReflection


class DailyExperienceImport(APIModel):
    version: Literal[1]
    time_zone: str = Field(min_length=1, max_length=64)
    activities: list[ImportPlanActivity] = Field(default_factory=list, max_length=100)
    reflections: list[ImportDailyReflection] = Field(default_factory=list, max_length=31)

    @field_validator("time_zone")
    @classmethod
    def validate_timezone(cls, value: str) -> str:
        try:
            ZoneInfo(value)
        except ZoneInfoNotFoundError as error:
            raise ValueError("timeZone must be a valid IANA time zone") from error
        return value

    @model_validator(mode="after")
    def reject_duplicate_records(self):
        activity_ids = [activity.id for activity in self.activities]
        reflection_dates = [reflection.date for reflection in self.reflections]
        if len(activity_ids) != len(set(activity_ids)):
            raise ValueError("Import cannot contain duplicate activity IDs")
        if len(reflection_dates) != len(set(reflection_dates)):
            raise ValueError("Import cannot contain duplicate reflection dates")
        return self


class DailyExperienceImportReport(APIModel):
    activities_imported: int
    activities_skipped: int
    reflections_imported: int
    reflections_skipped: int
    links_removed: int
