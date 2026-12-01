from datetime import datetime
from typing import Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field

from .movies import MovieSummary
from .recommendations import ModelSummary, RankedMovie


EvaluationSplit = Literal["valid", "test"]


class SplitDescription(BaseModel):
    split: EvaluationSplit
    source_file: str
    purpose: Literal["retrospective_holdout", "checkpoint_selection"]


CurveLine = Literal["v1_no_ureg", "v2_full_lightgnn"]
CurveSelection = Literal["all", "v1_no_ureg", "v2_full_lightgnn"]


class CurvePoint(BaseModel):
    model_config = ConfigDict(allow_inf_nan=False)
    model_key: str
    is_online_enabled: bool
    prn_step: int | None = None
    recall20: float | None = None
    ndcg20: float | None = None
    edge_preserve_ratio: float | None = None
    emb_preserve_ratio: float | None = None
    target_edge_ratio: float | None = None
    target_emb_ratio: float | None = None
    recall_vs_teacher_pct: float | None = None
    recall_vs_mid_teacher_pct: float | None = None
    raw_ckpt_mib: float | None = None
    disk_fp16_mib: float | None = None
    disk_fp32_mib: float | None = None
    mobile_sparse_mib: float | None = None
    mobile_int8_mib: float | None = None


class CurveBaselines(BaseModel):
    teacher: CurvePoint | None = None
    mid_teacher: CurvePoint | None = None


class EvaluationCurves(BaseModel):
    source: Literal["pareto_json", "training_csv", "registry_fallback"]
    dataset: str
    metric_split: SplitDescription
    baselines: CurveBaselines
    series: dict[CurveLine, list[CurvePoint]]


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
    model_config = ConfigDict(allow_inf_nan=False)
    top_k: int = Field(gt=0)
    samples: int = Field(gt=0)
    p50_ms: float = Field(ge=0)
    p95_ms: float = Field(ge=0)


BenchmarkSource = Literal["server_offline", "server_realtime", "mobile_edge"]


class BenchmarkLog(BaseModel):
    log_id: int
    model_key: str
    source: BenchmarkSource
    device_name: str
    created_at: datetime
    protocol: str | None
    split: EvaluationSplit | None
    inference_latency_ms: float
    cold_load_ms: float | None
    peak_rss_mb: float | None
    top20_jaccard: float | None
    ranking: RankTiming | None


class BenchmarkLogs(BaseModel):
    items: list[BenchmarkLog]
    total: int
    page: int
    page_size: int
    devices: list[str]
    protocols: list[str]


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
    preparation_ms: float
    was_cached: bool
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
    history_offset: int
    history_limit: int
    edges: list[GraphEdge]
    initial_embeddings: list[InitialEmbedding]
