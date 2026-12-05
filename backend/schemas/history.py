from datetime import datetime
from decimal import Decimal
from typing import Annotated, Literal

from fastapi import Path

from pydantic import BaseModel, Field, StringConstraints, field_validator, model_validator

from .common import InputModel, Page, PageNumber, PageSize
from .movies import Genre, MovieSummary
from .profile import RuntimeBucket


Split = Literal["train", "valid", "test", "unassigned"]
TimelineFilter = Literal["all", "favorites", "negative", "views", "hidden"]
CreditName = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=200, pattern=r"^[^\x00]+$")]
ViewId = Annotated[int, Path(ge=1, le=9_223_372_036_854_775_807)]
ALLOWED_RATINGS = {Decimal(step) / 2 for step in range(1, 11)}


class TimelineQuery(BaseModel):
    filter: TimelineFilter = "all"
    page: PageNumber = 1
    page_size: PageSize = 20
    genre: Genre | None = None
    decade: Annotated[int, Field(ge=1870, le=2100, multiple_of=10)] | None = None
    director: CreditName | None = None
    actor: CreditName | None = None
    month: Annotated[str, Field(pattern=r"^\d{4}-(0[1-9]|1[0-2])$")] | None = None
    runtime: RuntimeBucket | None = None


class ViewCreate(InputModel):
    dwell_seconds: int | None = Field(default=None, ge=0, le=2_147_483_647)
    persona_app_user_id: int | None = Field(default=None, gt=0, le=9_223_372_036_854_775_807)


class DwellWrite(InputModel):
    dwell_seconds: int = Field(ge=0, le=2_147_483_647)


class MovieView(BaseModel):
    view_id: int
    movie_id: int
    persona_app_user_id: int | None
    viewed_at: datetime
    dwell_seconds: int | None


class ViewHistoryItem(MovieView):
    movie: MovieSummary


class PreferenceWrite(InputModel):
    rating: Decimal | None = Field(
        default=None, ge=Decimal("0.5"), le=Decimal("5"), multiple_of=Decimal("0.5")
    )
    is_favorite: bool = False
    is_disliked: bool = False
    watched: bool = False
    is_hidden: bool = False

    @field_validator("rating")
    @classmethod
    def validate_rating(cls, rating: Decimal | None) -> Decimal | None:
        # Compare exact values so decimal-context rounding cannot admit a near match.
        if rating is not None and rating not in ALLOWED_RATINGS:
            raise ValueError("Rating must be between 0.5 and 5.0 in half-point increments")
        return rating

    @model_validator(mode="after")
    def validate_feedback(self):
        if self.is_favorite and self.is_disliked:
            raise ValueError("A movie cannot be both a favorite and disliked")
        return self


class Preference(BaseModel):
    movie_id: int
    rating: float | None = None
    is_favorite: bool = False
    is_disliked: bool = False
    watched_at: datetime | None = None
    is_hidden: bool = False
    updated_at: datetime | None = None


class PreferenceDetail(Preference):
    baseline_rating: float | None = None


class InteractionHistoryItem(BaseModel):
    movie: MovieSummary
    rating: float | None
    activity_at: datetime
    watched_at: datetime | None
    is_favorite: bool
    is_disliked: bool


class TimelineEntry(BaseModel):
    movie: MovieSummary
    kind: Literal["view", "interaction"]
    view_id: int | None
    event_at: datetime
    rating: float | None
    watched_at: datetime | None
    is_favorite: bool
    is_disliked: bool
    has_override: bool
    override_rating: float | None
    is_hidden: bool
    dwell_seconds: int | None
    view_count: int = 0


class DatasetRating(BaseModel):
    movie: MovieSummary
    rating: float
    rated_at: datetime
    model_split: Literal["train", "valid", "test"] | None


class DatasetHistory(Page[DatasetRating]):
    user_id: int
    user_idx: int | None
