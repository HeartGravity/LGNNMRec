from typing import Annotated, Literal

from fastapi import Path, Query
from pydantic import BaseModel

from .movies import MovieSummary


ModelKey = Annotated[str, Path(min_length=1, max_length=120, pattern=r"^[^\x00]+$")]
ModelChoice = Annotated[str | None, Query(min_length=1, max_length=120, pattern=r"^[^\x00]+$")]
TopK = Annotated[int, Query(ge=1, le=100)]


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
