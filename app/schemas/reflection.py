from datetime import date, datetime
import math
from typing import Literal
from uuid import UUID

from pydantic import Field, field_validator, model_validator

from app.schemas.base import APIModel


class CurvePoint(APIModel):
    x: float = Field(ge=0, le=1)
    y: float = Field(ge=0, le=1)

    @field_validator("x", "y")
    @classmethod
    def finite_coordinate(cls, value: float) -> float:
        if not math.isfinite(value):
            raise ValueError("Coordinates must be finite")
        return value


class MomentMarker(APIModel):
    kind: Literal["flare", "shadow"]
    x: float = Field(ge=0, le=1)
    note: str = Field(default="", max_length=280)

    @field_validator("x")
    @classmethod
    def finite_coordinate(cls, value: float) -> float:
        if not math.isfinite(value):
            raise ValueError("Coordinates must be finite")
        return value

    @field_validator("note")
    @classmethod
    def clean_note(cls, value: str) -> str:
        return value.strip()


class ReflectionWrite(APIModel):
    word: str = Field(default="", max_length=48)
    paragraph: str = Field(default="", max_length=4000)
    person: str = Field(default="", max_length=120)
    curve: list[CurvePoint] = Field(default_factory=list, max_length=512)
    markers: list[MomentMarker] = Field(default_factory=list, max_length=2)
    expected_revision: int | None = Field(ge=1)

    @field_validator("word")
    @classmethod
    def clean_word(cls, value: str) -> str:
        result = value.strip()
        if result and any(character.isspace() for character in result):
            raise ValueError("word must contain a single word")
        return result

    @field_validator("paragraph", "person")
    @classmethod
    def trim_text(cls, value: str) -> str:
        return value.strip()

    @model_validator(mode="after")
    def validate_graph(self):
        if any(right.x < left.x for left, right in zip(self.curve, self.curve[1:])):
            raise ValueError("Curve points must be ordered from morning to evening")
        kinds = [marker.kind for marker in self.markers]
        if len(set(kinds)) != len(kinds):
            raise ValueError("Only one marker of each kind is allowed")
        if self.markers and not self.curve:
            raise ValueError("Draw the day curve before adding markers")
        if self.curve and any(marker.x < self.curve[0].x or marker.x > self.curve[-1].x for marker in self.markers):
            raise ValueError("Markers must be placed on the curve")
        return self


class DailyReflectionRead(APIModel):
    id: str
    date: date
    word: str
    paragraph: str
    person: str
    curve: list[CurvePoint]
    markers: list[MomentMarker]
    revision: int
    created_at: datetime
    updated_at: datetime


class ImportDailyReflection(APIModel):
    id: str | None = None
    date: date
    word: str = Field(default="", max_length=48)
    paragraph: str = Field(default="", max_length=4000)
    person: str = Field(default="", max_length=120)
    curve: list[CurvePoint] = Field(default_factory=list, max_length=512)
    markers: list[MomentMarker] = Field(default_factory=list, max_length=2)

    @field_validator("id")
    @classmethod
    def validate_id(cls, value: str | None) -> str | None:
        if value is None:
            return None
        try:
            return str(UUID(value))
        except ValueError as error:
            raise ValueError("id must be a valid UUID") from error

    @field_validator("word")
    @classmethod
    def clean_word(cls, value: str) -> str:
        result = value.strip()
        if result and any(character.isspace() for character in result):
            raise ValueError("word must contain a single word")
        return result

    @field_validator("paragraph", "person")
    @classmethod
    def trim_text(cls, value: str) -> str:
        return value.strip()

    @model_validator(mode="after")
    def validate_graph(self):
        if any(right.x < left.x for left, right in zip(self.curve, self.curve[1:])):
            raise ValueError("Curve points must be ordered from morning to evening")
        kinds = [marker.kind for marker in self.markers]
        if len(set(kinds)) != len(kinds):
            raise ValueError("Only one marker of each kind is allowed")
        if self.markers and not self.curve:
            raise ValueError("Draw the day curve before adding markers")
        if self.curve and any(marker.x < self.curve[0].x or marker.x > self.curve[-1].x for marker in self.markers):
            raise ValueError("Markers must be placed on the curve")
        return self


