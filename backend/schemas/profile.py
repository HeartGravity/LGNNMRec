from datetime import datetime
from typing import Annotated

from pydantic import BaseModel, Field

from .accounts import Me


Index = Annotated[float, Field(ge=0, le=1)]


class TasteCard(BaseModel):
    archetype_title: str
    archetype_subtitle: str
    badges: list[str]
    mainstream_index: Index
    strictness_index: Index
    genre_diversity: Index
    vintage_index: Index


class TasteOverview(BaseModel):
    movie_count: int
    interaction_count: int
    preference_count: int
    rating_count: int
    favorite_count: int
    disliked_count: int
    watched_count: int
    view_count: int
    dwell_seconds: int
    avg_rating: float | None
    catalog_avg_rating: float | None
    rating_delta: float | None
    star_distribution: dict[str, int]
    first_activity_at: datetime | None
    last_activity_at: datetime | None
    first_release_year: int | None
    last_release_year: int | None


class CompactMovie(BaseModel):
    movie_id: int
    title: str
    release_year: int | None
    poster_url: str | None
    alternate_poster_url: str | None


class PersonTaste(BaseModel):
    name: str
    movie_count: int
    representative_movies: list[CompactMovie]


class GenreTaste(BaseModel):
    genre: str
    movie_count: int
    avg_rating: float | None
    favorite_count: int
    disliked_count: int


class ActivityMonth(BaseModel):
    month: str
    preference_count: int
    view_count: int


class DwellMovie(BaseModel):
    movie: CompactMovie
    dwell_seconds: int
    view_count: int


class TasteProfile(BaseModel):
    context: Me
    is_cold_start: bool
    persona_card: TasteCard
    overview: TasteOverview
    genre_preferences: list[GenreTaste]
    decade_distribution: dict[int, int]
    runtime_buckets: dict[str, int]
    top_directors: list[PersonTaste]
    top_actors: list[PersonTaste]
    activity_timeline: list[ActivityMonth]
    unrated_high_dwell: list[DwellMovie]
