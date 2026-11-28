from datetime import date
from typing import Annotated

from fastapi import Path
from pydantic import BaseModel, StringConstraints


MovieId = Annotated[int, Path(ge=1, le=2_147_483_647)]
Genre = Annotated[
    str, StringConstraints(strip_whitespace=True, min_length=1, max_length=40, pattern=r"^[^\x00]+$")
]


class MovieSummary(BaseModel):
    movie_id: int
    item_idx: int | None
    title: str
    original_title: str
    movielens_title: str
    release_year: int | None
    genres: list[str]
    poster_url: str | None
    alternate_poster_url: str | None
    ml_rating_count: int
    ml_avg_rating: float | None
    popularity_score: float


class MovieDetail(MovieSummary):
    overview: str | None
    release_date: date | None
    runtime_minutes: int | None
    directors: list[str]
    cast_names: list[str]
    tmdb_rating: float | None
    backdrop_path: str | None
