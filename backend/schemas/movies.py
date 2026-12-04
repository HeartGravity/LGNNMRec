from datetime import date
from typing import Annotated, Literal, Self

from fastapi import Path
from pydantic import BaseModel, Field, StringConstraints, model_validator

from .common import PageNumber, PageSize


MovieId = Annotated[int, Path(ge=1, le=2_147_483_647)]
Genre = Annotated[
    str, StringConstraints(strip_whitespace=True, min_length=1, max_length=40, pattern=r"^[^\x00]+$")
]


Year = Annotated[int, Field(ge=1870, le=2100)]
Runtime = Annotated[int, Field(ge=0, le=32767)]


class CatalogQuery(BaseModel):
    q: Annotated[str, Field(max_length=120, pattern=r"^[^\x00]*$")] | None = None
    genre: Genre | None = None
    year: Year | None = None
    model_only: bool = False
    sort: Literal[
        "popular", "newest", "title", "movie_id", "rating", "hidden_gems", "runtime_asc", "relevance",
        "most_rated", "combined_rating",
    ] = "popular"
    page: PageNumber = 1
    page_size: PageSize = 20
    year_min: Year | None = None
    year_max: Year | None = None
    has_year: bool | None = None
    min_runtime: Runtime | None = None
    max_runtime: Runtime | None = None
    min_rating: Annotated[float, Field(ge=0, le=5)] | None = None
    has_poster: bool | None = None
    has_backdrop: bool | None = None
    director: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=120, pattern=r"^[^\x00]+$")] | None = None

    @model_validator(mode="after")
    def validate_ranges(self) -> Self:
        if self.year_min is not None and self.year_max is not None and self.year_min > self.year_max:
            raise ValueError("year_min exceeds year_max")
        if self.year is not None and not (self.year_min or 1870) <= self.year <= (self.year_max or 2100):
            raise ValueError("year is outside the requested range")
        if self.min_runtime is not None and self.max_runtime is not None and self.min_runtime > self.max_runtime:
            raise ValueError("min_runtime exceeds max_runtime")
        return self


class MovieSummary(BaseModel):
    movie_id: int
    item_idx: int | None
    title: str
    original_title: str
    movielens_title: str
    title_zh: str | None = None
    title_en: str | None = None
    release_year: int | None
    genres: list[str]
    poster_url: str | None
    alternate_poster_url: str | None
    ml_rating_count: int
    ml_avg_rating: float | None
    popularity_score: float
    backdrop_path: str | None
    runtime_minutes: int | None
    tmdb_rating: float | None
    directors: list[str]


class TrendingMovie(MovieSummary):
    overview: str | None


class CatalogMovie(MovieSummary):
    combined_rating: float | None


class MovieDetail(MovieSummary):
    overview: str | None
    release_date: date | None
    cast_names: list[str]


class SimilarMovie(BaseModel):
    rank: int
    similarity_score: float
    movie: MovieSummary


class SimilarMovies(BaseModel):
    movie_id: int
    source: Literal["model", "genre_fallback"]
    model_key: str | None
    top_k: int
    inference_ms: float | None
    items: list[SimilarMovie]
