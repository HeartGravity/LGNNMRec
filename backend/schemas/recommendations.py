from typing import Annotated, Literal
from uuid import UUID

from fastapi import Path, Query
from pydantic import BaseModel, Field

from .movies import Genre, MovieSummary


ModelKey = Annotated[str, Path(min_length=1, max_length=120, pattern=r"^[^\x00]+$")]
ModelChoice = Annotated[str | None, Query(min_length=1, max_length=120, pattern=r"^[^\x00]+$")]
TopK = Annotated[int, Query(ge=1, le=100)]
ERAS = {"classic": (None, 1989), "millennium": (1990, 2005), "modern": (2006, None)}
RUNTIMES = {"short": (None, 95), "standard": (96, 130), "epic": (131, None)}


class ModelSummary(BaseModel):
    model_key: str
    display_name: str
    stage: Literal["teacher", "mid_teacher", "student"]
    version_line: str
    gnn_layer: int
    prn_step: int | None
    is_online_enabled: bool
    is_default: bool
    emb_preserve_ratio: float
    edge_preserve_ratio: float
    disk_fp16_mb: float | None
    mobile_item_sparse_mb: float | None = None
    is_loaded: bool = False
    artifact_load_ms: float | None = None
    propagation_ms: float | None = None


class RankedMovie(BaseModel):
    rank: int
    score: float
    movie: MovieSummary
    hit: bool | None = None


class TestEvaluation(BaseModel):
    split: Literal["test"] = "test"
    source_file: Literal["tstMat.pkl"] = "tstMat.pkl"
    cutoff: int
    evaluated_items: int
    relevant_count: int
    hits: int
    hit_at_k: bool | None


class Recommendation(BaseModel):
    strategy: Literal["dataset", "cold_start_graph", "popular"]
    model_key: str | None = None
    user_id: int | None = None
    user_idx: int | None = None
    seed_count: int = 0
    top_k: int
    inference_ms: float | None = None
    items: list[RankedMovie]
    test_evaluation: TestEvaluation | None = None


class DailyMood(BaseModel):
    genres: list[Genre] = Field(default_factory=list, max_length=24)
    era: Literal["any", "classic", "millennium", "modern"] = "any"
    runtime: Literal["any", "short", "standard", "epic"] = "any"
    exploration: int = Field(50, ge=0, le=100)


class DailyTuningQuery(DailyMood):
    batch: int | None = Field(None, ge=0, le=999)


class DailyCandidates(BaseModel):
    matched_count: int
    candidates: list[MovieSummary]
    next_batch: int | None = None


class DailyTuning(DailyCandidates):
    interaction_count: int


class DailyRequest(DailyMood):
    anchor_movie_ids: list[Annotated[int, Field(ge=1, le=2_147_483_647)]] = Field(default_factory=list, max_length=3)
    model_key: str | None = Field(None, min_length=1, max_length=120, pattern=r"^[^\x00]+$")
    include_test_hits: bool = False


class RelatedMovie(BaseModel):
    movie_id: int
    title: str
    similarity: float
    source: Literal["anchor", "history"]


class DailyMovie(RankedMovie):
    overview: str | None = None
    matched_genres: list[str] = Field(default_factory=list)
    matched_era: bool = False
    matched_runtime: bool = False
    baseline_fill: bool = False
    related: RelatedMovie | None = None


class DailyRecommendation(Recommendation):
    run_id: UUID | None = None
    items: list[DailyMovie]
    candidate_count: int
    rerank_ms: float
    reserve: DailyMovie | None = None


class DailyScore(BaseModel):
    candidate_rank: int
    rank_prior: float
    genre_bonus: float
    era_bonus: float
    runtime_bonus: float
    exploration_adjustment: float
    anchor_bonus: float
    rerank_score: float
    popular_reserve: bool = False
