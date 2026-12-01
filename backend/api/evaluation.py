from collections import Counter
import logging
from itertools import combinations
from time import perf_counter
from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, HTTPException, Query, Request
from psycopg.errors import InsufficientPrivilege
from pydantic import StringConstraints, ValidationError

from ..core.database import DatabasePool
from ..evaluation.curves import read_curves
from ..evaluation.metrics import CUTOFFS, SPLITS, ranking_metrics
from ..inference.engine import ModelSpec, ModelUnavailable
from ..inference.inspection import inspect_model
from ..inference.manager import ModelManager
from ..repositories.benchmarks import benchmark_logs
from ..repositories.dataset import training_items
from ..repositories.evaluation import evaluation_runs, labeled_items, load_run, training_history
from ..repositories.models import find_model, list_models
from ..repositories.movies import movies_by_item_index
from ..schemas.common import DatasetUserId, DatasetUserIndex, PageNumber, PageSize
from ..schemas.evaluation import (
    AccuracyAtK,
    BenchmarkLog,
    BenchmarkLogs,
    BenchmarkSource,
    ComparisonModel,
    ComparisonMovie,
    CurveSelection,
    EvaluationCurves,
    EvaluationDashboard,
    EvaluationRun,
    EvaluationSplit,
    GraphEdge,
    InitialEmbedding,
    ModelEvaluation,
    ModelExplanation,
    OfflineResult,
    PairOverlap,
    RankTiming,
    RunHistory,
    UserComparison,
)
from ..schemas.movies import MovieSummary
from ..schemas.recommendations import ModelChoice, TopK
from .model_dependencies import Models, model_summary, require_indexed_user, require_online_model


router = APIRouter(prefix="/evaluation", tags=["evaluation"])
CompareKey = Annotated[str, StringConstraints(min_length=1, max_length=120)]
CompareKeys = Annotated[list[CompareKey] | None, Query(min_length=1, max_length=4)]


@router.get("/curves")
def pruning_curves(request: Request, pool: DatabasePool, version_line: CurveSelection = "all") -> EvaluationCurves:
    with pool.connection() as conn:
        rows = list_models(conn)
    try:
        return read_curves(request.app.state.curves_path, rows, version_line, request.app.state.curves_training_root)
    except (OSError, KeyError, TypeError, ValueError, AttributeError, OverflowError) as exc:
        logging.getLogger("uvicorn.error").warning("Cannot read pruning curves: %s", exc)
        raise HTTPException(503, "Pruning curve data unavailable") from None


BenchmarkFilter = Annotated[str | None, Query(min_length=1, max_length=160, pattern=r"^[^\x00]+$")]


@router.get("/benchmarks")
def benchmark_records(
    pool: DatabasePool, source: BenchmarkSource = "server_offline", model_key: ModelChoice = None,
    device: BenchmarkFilter = None, protocol: BenchmarkFilter = None,
    page: PageNumber = 1, page_size: PageSize = 10,
) -> BenchmarkLogs:
    try:
        with pool.connection() as conn:
            rows, total, devices, protocols = benchmark_logs(conn, source, model_key, device, protocol, page_size, (page - 1) * page_size)
    except InsufficientPrivilege:
        raise HTTPException(503, "Apply db/migrations/002_benchmark_read.sql to query benchmark results") from None
    items = []
    for row in rows:
        try:
            row["ranking"] = RankTiming.model_validate(row["ranking"]) if row["ranking"] is not None else None
        except ValidationError:
            row["ranking"] = None
        row["split"] = row["split"] if row["split"] in SPLITS else None
        items.append(BenchmarkLog.model_validate(row))
    return BenchmarkLogs(items=items, total=total, page=page, page_size=page_size, devices=devices, protocols=protocols)


def describe_run(rows: list[dict]) -> EvaluationRun:
    first = rows[0]
    return EvaluationRun(
        run_id=first["payload"]["run_id"], cohort=first["payload"]["cohort"], device_name=first["device_name"],
        created_at=max(row["created_at"] for row in rows), model_keys=[row["model_key"] for row in rows],
    )


def summarize_model(
    row: dict, manager: ModelManager, registered_teacher_bytes: int | None, report: dict | None,
) -> ModelEvaluation:
    meta = row["metrics_json"]
    artifact = (meta.get("artifacts") or {}).get("fp16") or {}
    artifact_bytes = artifact.get("bytes")
    dim, edges = meta.get("dim"), meta.get("edge_nnz")
    users, movies = meta.get("n_users"), meta.get("n_items")
    dev = meta.get("development_metrics")
    offline = None
    if report is not None:
        payload = report["payload"]
        if (
            artifact.get("sha256") == payload.get("artifact_sha256")
            and meta.get("dataset_fingerprint") == payload.get("dataset_fingerprint")
        ):
            offline = OfflineResult(
                **payload, cold_load_ms=report["cold_load_ms"], peak_process_rss_mib=report["peak_rss_mb"],
            )

    return ModelEvaluation(
        model=model_summary(row, manager), fp16_bytes=artifact_bytes, retained_embedding_entries=meta.get("emb_nnz"),
        embedding_entries=(users + movies) * dim if None not in (users, movies, dim) else None,
        retained_edge_entries=edges, original_edges=meta.get("orig_edges"),
        estimated_spmm_gflops=2 * edges * dim * row["gnn_layer"] / 1e9 if None not in (edges, dim) else None,
        fp16_reduction_vs_teacher=(
            1 - artifact_bytes / registered_teacher_bytes if registered_teacher_bytes and artifact_bytes else None
        ),
        fp16_export_parity_jaccard_at_20=(artifact.get("parity") or {}).get("top20_jaccard"),
        checkpoint_selection_at_20=(
            AccuracyAtK(k=20, recall=dev.get("recall20"), ndcg=dev.get("ndcg20")) if dev else None
        ),
        offline=offline,
    )


@router.get("/runs")
def run_history(
    pool: DatabasePool, split: EvaluationSplit = "valid", limit: Annotated[int, Query(ge=1, le=100)] = 20,
) -> RunHistory:
    try:
        with pool.connection() as conn:
            runs = evaluation_runs(conn, split, limit)
    except InsufficientPrivilege:
        raise HTTPException(503, "Apply db/migrations/002_benchmark_read.sql to query benchmark results") from None
    return RunHistory(data_split=SPLITS[split], runs=runs)


@router.get("/models")
def dashboard(
    pool: DatabasePool, manager: Models, split: EvaluationSplit = "valid", run_id: UUID | None = None,
) -> EvaluationDashboard:
    try:
        with pool.connection() as conn:
            model_rows = list_models(conn)
            if run_id is None:
                latest = evaluation_runs(conn, split, 1)
                reports = load_run(conn, split, latest[0]["run_id"]) if latest else []
            else:
                reports = load_run(conn, split, str(run_id))
                if not reports:
                    raise HTTPException(404, "Evaluation run not found for this split")
    except InsufficientPrivilege:
        raise HTTPException(503, "Apply db/migrations/002_benchmark_read.sql to query benchmark results") from None
    by_key = {row["model_key"]: row for row in reports}
    teacher = next((row for row in model_rows if row["stage"] == "teacher"), None)
    teacher_artifact = (teacher["metrics_json"].get("artifacts") or {}).get("fp16") if teacher else None
    teacher_bytes = teacher_artifact.get("bytes") if teacher_artifact else None
    return EvaluationDashboard(
        data_split=SPLITS[split], run=describe_run(reports) if reports else None,
        teacher_model_key=teacher["model_key"] if teacher else None,
        models=[summarize_model(row, manager, teacher_bytes, by_key.get(row["model_key"])) for row in model_rows],
    )


def select_comparison_models(rows: list[dict], keys: list[str] | None) -> list[ModelSpec]:
    by_key = {row["model_key"]: row for row in rows}
    if keys is None:
        online = [row for row in rows if row["is_online_enabled"]]
        baseline = next((row for row in online if row["stage"] == "teacher"), online[0] if online else None)
        other = next((row for row in online if row != baseline), None)
        if baseline is None or other is None:
            raise HTTPException(409, "At least two online models are required for comparison")
        keys = [baseline["model_key"], other["model_key"]]
    if len(keys) != len(set(keys)):
        raise HTTPException(422, "Specify distinct model keys")
    return [ModelSpec.from_registry(require_online_model(by_key.get(key), key)) for key in keys]


def compare_overlap(left: ComparisonModel, right: ComparisonModel) -> PairOverlap:
    left_ids = {item.movie.movie_id for item in left.items}
    right_ids = {item.movie.movie_id for item in right.items}
    common = [item.movie.movie_id for item in left.items if item.movie.movie_id in right_ids]
    union = len(left_ids | right_ids)
    return PairOverlap(
        left_model_key=left.model_key, right_model_key=right.model_key,
        intersection_count=len(common), union_count=union, jaccard=len(common) / union if union else None,
        shared_movie_ids=common,
    )


@router.get("/compare")
def compare(
    pool: DatabasePool,
    manager: Models,
    user_id: DatasetUserId = None,
    user_idx: DatasetUserIndex = None,
    model_key: CompareKeys = None,
    top_k: TopK = 20,
    split: EvaluationSplit = "valid",
) -> UserComparison:
    with pool.connection() as conn:
        user = require_indexed_user(conn, user_id, user_idx)
        interactions = labeled_items(conn, user["user_id"], split)
        specs = select_comparison_models(list_models(conn), model_key)

    timings = {}
    rankings = {}
    for spec in specs:
        started = perf_counter()
        model = manager.cached(spec, touch=True)
        was_cached = model is not None
        if model is None:
            model = manager.get(spec)
        ranking_started = perf_counter()
        rankings[spec.key] = model.recommend_user(user["user_idx"], interactions["train"], max(top_k, *CUTOFFS))
        timings[spec.key] = {
            "inference_ms": (perf_counter() - ranking_started) * 1000,
            "preparation_ms": (ranking_started - started) * 1000,
            "was_cached": was_cached,
        }
        del model
    indices = sorted({index for ranking in rankings.values() for index, _ in ranking[:top_k]})
    with pool.connection() as conn:
        movies = movies_by_item_index(conn, indices)
    if len(movies) != len(indices):
        raise ModelUnavailable("Comparison results are missing item_idx mappings in PostgreSQL")

    results = []
    truth = interactions[split]
    movie_cards = {index: MovieSummary.model_validate(row) for index, row in movies.items()}
    for key, ranking in rankings.items():
        items = [
            ComparisonMovie(rank=rank, score=score, movie=movie_cards[index], hit=index in truth if truth else None)
            for rank, (index, score) in enumerate(ranking[:top_k], start=1)
        ]
        histogram = Counter(genre for item in items for genre in set(item.movie.genres))
        results.append(ComparisonModel(
            model_key=key, **timings[key], genre_counts=dict(sorted(histogram.items())), items=items,
            metrics=ranking_metrics([index for index, _ in ranking], truth),
        ))
    return UserComparison(
        **user, top_k=top_k, data_split=SPLITS[split], relevant_count=len(truth), models=results,
        overlaps=[compare_overlap(left, right) for left, right in combinations(results, 2)],
    )


@router.get("/explanation")
def explanation(
    pool: DatabasePool,
    manager: Models,
    user_id: DatasetUserId = None,
    user_idx: DatasetUserIndex = None,
    model_key: ModelChoice = None,
    history_limit: Annotated[int, Query(ge=1, le=100)] = 30,
    history_offset: Annotated[int, Query(ge=0, le=2_147_483_647)] = 0,
    top_k: Annotated[int, Query(ge=1, le=12)] = 5,
    include_embeddings: bool = True,
) -> ModelExplanation:
    with pool.connection() as conn:
        user = require_indexed_user(conn, user_id, user_idx)
        spec = ModelSpec.from_registry(require_online_model(find_model(conn, model_key), model_key))
        train = set(training_items(conn, user["user_id"]))
        history = training_history(conn, user["user_id"], history_limit, history_offset)

    recommended_indices = []
    if include_embeddings:
        model = manager.get(spec)
        ranking = model.recommend_user(user["user_idx"], train, top_k)
        recommended_indices = [index for index, _ in ranking]
    explained_indices = [row["item_idx"] for row in history]
    weights, embeddings = inspect_model(
        spec, manager.root, user["user_idx"], explained_indices, recommended_indices,
        include_embeddings=include_embeddings,
    )
    with pool.connection() as conn:
        indices = sorted(set(explained_indices + recommended_indices))
        rows = movies_by_item_index(conn, indices)
    if len(rows) != len(indices):
        raise ModelUnavailable("Explanation results are missing item_idx mappings in PostgreSQL")

    edges = []
    for row in history:
        index = row["item_idx"]
        movie_to_user, user_to_movie = weights[index]
        edges.append(GraphEdge(
            movie=MovieSummary.model_validate(rows[index]), rating=row["rating"], rated_at=row["rated_at"],
            movie_to_user_weight=movie_to_user, user_to_movie_weight=user_to_movie,
            retained=bool(movie_to_user or user_to_movie),
        ))
    vectors = []
    if include_embeddings:
        user_values = embeddings[user["user_idx"]]
        vectors.append(InitialEmbedding(
            kind="user", index=user["user_idx"], values=user_values, nonzero=sum(value != 0 for value in user_values),
        ))
    for index in recommended_indices:
        values = embeddings[spec.n_users + index]
        vectors.append(InitialEmbedding(
            kind="movie", index=index, movie_id=rows[index]["movie_id"], title=rows[index]["title"],
            values=values, nonzero=sum(value != 0 for value in values),
        ))
    return ModelExplanation(
        **user, model_key=spec.key, embedding_dim=spec.dim, train_interaction_count=len(train),
        history_offset=history_offset, history_limit=history_limit, edges=edges, initial_embeddings=vectors,
    )
