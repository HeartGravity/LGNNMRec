from datetime import datetime
from typing import Literal
from uuid import UUID

from pydantic import BaseModel

from .movies import MovieSummary
from .recommendations import ModelSummary, RankedMovie


EvaluationSplit = Literal["valid", "test"]


class SplitDescription(BaseModel):
    split: EvaluationSplit
    source_file: str
    purpose: Literal["retrospective_holdout", "checkpoint_selection"]


class AccuracyAtK(BaseModel):
    k: int
    recall: float | None
    ndcg: float | None


class UserAccuracyAtK(AccuracyAtK):
    hits: int


class Cohort(BaseModel):
    mode: Literal["sample", "full"]
    users: int
    eligible_users: int
    seed: int | None


class EvaluationRun(BaseModel):
    run_id: UUID
    device_name: str
    created_at: datetime
    cohort: Cohort
    model_keys: list[str]


class RunHistory(BaseModel):
    data_split: SplitDescription
    runs: list[EvaluationRun]


class RankTiming(BaseModel):
    top_k: int
    samples: int
    p50_ms: float
    p95_ms: float


class OfflineResult(BaseModel):
    artifact_sha256: str
    dataset_fingerprint: str
    cohort_sha256: str
    runtime: dict[str, int | str | None]
    quality: list[AccuracyAtK]
    artifact_load_ms: float
    propagation_ms: float
    cold_load_ms: float | None
    peak_process_rss_mib: float | None
    ranking: RankTiming


class ModelEvaluation(BaseModel):
    model: ModelSummary
    embedding_entries: int | None
    retained_embedding_entries: int | None
    retained_edge_entries: int | None
    original_edges: int | None
    estimated_spmm_gflops: float | None
    fp16_bytes: int | None
    fp16_reduction_vs_teacher: float | None
    fp16_export_parity_jaccard_at_20: float | None
    checkpoint_selection_at_20: AccuracyAtK | None = None
    offline: OfflineResult | None = None


class EvaluationDashboard(BaseModel):
    data_split: SplitDescription
    run: EvaluationRun | None
    teacher_model_key: str | None
    models: list[ModelEvaluation]


class ComparisonMovie(RankedMovie):
    hit: bool | None


class ComparisonModel(BaseModel):
    model_key: str
    inference_ms: float
    metrics: list[UserAccuracyAtK]
    genre_counts: dict[str, int]
    items: list[ComparisonMovie]


class PairOverlap(BaseModel):
    left_model_key: str
    right_model_key: str
    intersection_count: int
    union_count: int
    jaccard: float | None
    shared_movie_ids: list[int]


class UserComparison(BaseModel):
    user_id: int
    user_idx: int
    top_k: int
    data_split: SplitDescription
    relevant_count: int
    models: list[ComparisonModel]
    overlaps: list[PairOverlap]


class GraphEdge(BaseModel):
    movie: MovieSummary
    rating: float
    rated_at: datetime
    retained: bool
    movie_to_user_weight: float
    user_to_movie_weight: float


class InitialEmbedding(BaseModel):
    kind: Literal["user", "movie"]
    index: int
    movie_id: int | None = None
    title: str | None = None
    nonzero: int
    values: list[float]


class ModelExplanation(BaseModel):
    model_key: str
    user_id: int
    user_idx: int
    embedding_dim: int
    train_interaction_count: int
    edges: list[GraphEdge]
    initial_embeddings: list[InitialEmbedding]
