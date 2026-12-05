from datetime import datetime
from typing import Literal
from uuid import UUID

from pydantic import BaseModel, Field

from .recommendations import DailyMood, DailyRecommendation, DailyScore


class SeedFilm(BaseModel):
    movie_id: int
    item_idx: int
    title: str


class IndexedUser(BaseModel):
    user_id: int
    user_idx: int


class RecommendationSnapshot(BaseModel):
    mood: DailyMood
    fallback_genres: list[str]
    anchors: list[SeedFilm]
    history: list[SeedFilm]
    user: IndexedUser | None
    excluded_indices: list[int]
    excluded_movie_ids: list[int]
    test_items: list[int] | None

    @property
    def can_run_model(self) -> bool:
        return bool(self.user or self.anchors or self.history)


class RunContext(BaseModel):
    mood: DailyMood
    fallback_genres: list[str]
    anchors: list[SeedFilm]
    history: list[SeedFilm]
    indexed_user: bool
    excluded_count: int
    comparable: bool


class RunModel(BaseModel):
    key: str
    artifact_sha256: str
    layers: int
    embedding_dim: int
    aggregation: Literal['sum', 'mean']
    residual: bool


class LayerMeasurement(BaseModel):
    layer: int
    elapsed_ms: float
    vector_norm: float


class RunTimings(BaseModel):
    context_ms: float | None
    preparation_ms: float | None = None
    artifact_load_ms: float | None = None
    propagation_ms: float | None = None
    inference_ms: float | None = None
    candidate_lookup_ms: float
    rerank_ms: float
    output_ms: float | None = None
    execution_ms: float


class CandidateScore(BaseModel):
    movie_id: int
    score: float


class RunAnalysis(BaseModel):
    context: RunContext
    model: RunModel | None
    model_state: Literal['warm', 'loaded', 'waited'] | None
    fallback: Literal['no_seeds', 'empty_model_result'] | None
    timings: RunTimings
    layers: list[LayerMeasurement]
    result: DailyRecommendation
    candidates: list[CandidateScore]
    scores: dict[int, DailyScore]


class RunDetail(RunAnalysis):
    run_id: UUID
    created_at: datetime


class RunListItem(BaseModel):
    run_id: UUID
    created_at: datetime
    strategy: Literal['dataset', 'cold_start_graph', 'popular']
    model_key: str | None
    candidate_count: int
    execution_ms: float


class RunList(BaseModel):
    items: list[RunListItem]
    total: int
    page: int
    page_size: int


class ReplayRequest(BaseModel):
    model_key: str = Field(min_length=1, max_length=120, pattern=r'^[^\x00]+$')
