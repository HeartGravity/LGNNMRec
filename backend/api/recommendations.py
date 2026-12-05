from time import perf_counter
from typing import Annotated
from uuid import UUID, uuid4

from fastapi import APIRouter, Depends, HTTPException, Query
from psycopg import Connection
from pydantic import TypeAdapter

from ..core.authentication import CurrentSession, Session, get_session_with_pool
from ..core.catalog_cache import PublicCatalogCache
from ..core.database import Database, DatabasePool
from ..inference.engine import ModelSpec, ModelUnavailable
from ..inference.recommendation_runs import run_daily
from ..repositories.daily import implicit_seeds, interaction_count, movies_for_ids, persona_seeds, tuning_movies
from ..repositories.dataset import find_persona_user, training_items
from ..repositories.evaluation import labeled_items
from ..repositories.models import find_model
from ..repositories.movies import movie_feedback, movies_by_item_index, popular_movies
from ..repositories.recommendation_runs import find_run, insert_run, list_runs
from ..schemas.common import DatasetUserId, DatasetUserIndex, PageNumber, PageSize
from ..schemas.movies import MovieSummary
from ..schemas.recommendations import (
    DailyCandidates, DailyMood, DailyRecommendation, DailyRequest, DailyTuning, DailyTuningQuery, ModelChoice, RankedMovie, Recommendation,
    TestEvaluation, TopK,
)
from ..schemas.recommendation_runs import RecommendationSnapshot, ReplayRequest, RunAnalysis, RunDetail, RunList
from .model_dependencies import Models, require_indexed_user, require_online_model


router = APIRouter(tags=["recommendations"])
RecommendationSession = Annotated[Session, Depends(get_session_with_pool)]
DAILY_CANDIDATES = TypeAdapter(DailyCandidates)


def with_movie_details(
    pool: DatabasePool, ranking: list[tuple[int, float]], test_items: set[int] | None = None,
) -> list[RankedMovie]:
    indices = [index for index, _ in ranking]
    with pool.connection() as conn:
        movies = movies_by_item_index(conn, indices)
    if len(movies) != len(indices):
        raise ModelUnavailable("Model results are missing item_idx mappings in PostgreSQL")
    return [
        RankedMovie(
            rank=rank, score=score, movie=MovieSummary.model_validate(movies[index]),
            hit=index in test_items if test_items and rank <= 20 else None,
        )
        for rank, (index, score) in enumerate(ranking, start=1)
    ]


def recommend_indexed(
    pool: DatabasePool, manager: Models, spec: ModelSpec, user: dict, excluded: set[int], top_k: int,
    test_items: set[int] | None = None,
) -> Recommendation:
    model = manager.get(spec)
    started = perf_counter()
    ranking = model.recommend_user(user["user_idx"], excluded, top_k)
    latency = (perf_counter() - started) * 1000
    items = with_movie_details(pool, ranking, test_items)
    comparison = None
    if test_items is not None:
        cutoff = min(top_k, 20)
        hits = sum(item.hit is True for item in items)
        comparison = TestEvaluation(
            cutoff=cutoff, evaluated_items=min(cutoff, len(items)), relevant_count=len(test_items),
            hits=hits, hit_at_k=bool(hits) if test_items else None,
        )
    return Recommendation(
        strategy="dataset", model_key=spec.key, **user, top_k=top_k, inference_ms=latency,
        items=items, test_evaluation=comparison,
    )


def recommend_popular(conn: Connection, genres: list[str], feedback: list[dict], top_k: int) -> Recommendation:
    movies = popular_movies(conn, genres, [row["movie_id"] for row in feedback], top_k)
    return Recommendation(
        strategy="popular", top_k=top_k,
        items=[
            RankedMovie(rank=rank, score=row["popularity_score"], movie=MovieSummary.model_validate(row))
            for rank, row in enumerate(movies, start=1)
        ],
    )


@router.get("/recommendations/dataset")
def dataset_recommendations(
    pool: DatabasePool,
    manager: Models,
    user_id: DatasetUserId = None,
    user_idx: DatasetUserIndex = None,
    model_key: ModelChoice = None,
    top_k: TopK = 20,
) -> Recommendation:
    with pool.connection() as conn:
        user = require_indexed_user(conn, user_id, user_idx)
        spec = ModelSpec.from_registry(require_online_model(find_model(conn, model_key), model_key))
        excluded = set(training_items(conn, user["user_id"]))
    return recommend_indexed(pool, manager, spec, user, excluded, top_k)


@router.get("/me/recommendations")
def my_recommendations(
    pool: DatabasePool,
    manager: Models,
    session: RecommendationSession,
    model_key: ModelChoice = None,
    top_k: TopK = 20,
    include_test_hits: bool = False,
) -> Recommendation:
    test_items = None
    with pool.connection() as conn:
        feedback = movie_feedback(conn, session.user.app_user_id, session.persona_id)
        excluded = {row["item_idx"] for row in feedback if row["item_idx"] is not None}
        if session.persona_id is not None:
            user = find_persona_user(conn, session.persona_id)
            if user is None or user["user_idx"] is None:
                raise HTTPException(409, "The active Persona has no MovieLens model index")
            spec = ModelSpec.from_registry(require_online_model(find_model(conn, model_key), model_key))
            if include_test_hits:
                labels = labeled_items(conn, user["user_id"], "test")
                excluded.update(labels["train"])
                test_items = labels["test"]
            else:
                excluded.update(training_items(conn, user["user_id"]))
        else:
            user = None
            seeds = [
                row["item_idx"] for row in feedback
                if row["item_idx"] is not None and not row["is_hidden"] and not row["is_disliked"]
                and (row["is_favorite"] or (row["rating"] is not None and row["rating"] >= 4))
            ]
            if not seeds:
                if model_key is not None:
                    require_online_model(find_model(conn, model_key), model_key)
                return recommend_popular(conn, session.user.preferred_genres, feedback, top_k)
            spec = ModelSpec.from_registry(require_online_model(find_model(conn, model_key), model_key))

    if user is not None:
        return recommend_indexed(pool, manager, spec, user, excluded, top_k, test_items)
    model = manager.get(spec)
    started = perf_counter()
    ranking = model.recommend_new_user(seeds, excluded, top_k)
    latency = (perf_counter() - started) * 1000
    if ranking is None:
        with pool.connection() as conn:
            return recommend_popular(conn, session.user.preferred_genres, feedback, top_k)
    return Recommendation(
        strategy="cold_start_graph", model_key=spec.key, seed_count=len(seeds), top_k=top_k,
        inference_ms=latency, items=with_movie_details(pool, ranking),
    )


@router.get("/me/recommendations/tuning")
def daily_tuning(
    conn: Database, session: CurrentSession, cache: PublicCatalogCache, tuning: Annotated[DailyTuningQuery, Query()],
) -> DailyTuning:
    def load():
        count, candidates, next_batch = tuning_movies(conn, tuning, tuning.batch)
        return DailyCandidates(matched_count=count, candidates=candidates, next_batch=next_batch)

    key = tuning.model_dump(mode="json")
    key["genres"] = sorted(set(tuning.genres))
    if tuning.batch is None:
        key.pop("exploration")
    preview = cache.get_or_load("daily-candidates", key, 180, DAILY_CANDIDATES, load)
    return DailyTuning(
        matched_count=preview.matched_count, candidates=preview.candidates, next_batch=preview.next_batch,
        interaction_count=interaction_count(conn, session.user.app_user_id, session.persona_id),
    )


@router.post("/me/recommendations")
def daily_recommendations(
    body: DailyRequest, pool: DatabasePool, manager: Models, session: RecommendationSession,
) -> DailyRecommendation:
    started = perf_counter()
    actor = session.user.app_user_id
    persona = session.persona_id
    test_items = None
    user = None
    with pool.connection() as conn:
        feedback = movie_feedback(conn, actor, persona)
        blocked = [row["movie_id"] for row in feedback if row["is_hidden"] or row["is_disliked"]]
        requested = list(dict.fromkeys(body.anchor_movie_ids))
        anchor_rows = movies_for_ids(conn, requested)
        if len(anchor_rows) != len(requested):
            raise HTTPException(422, "Anchor films must belong to the model catalog")
        anchors = [row for row in anchor_rows if row["movie_id"] not in blocked]
        excluded = {row["item_idx"] for row in feedback + anchor_rows if row["item_idx"] is not None}
        excluded_ids = list({row["movie_id"] for row in feedback + anchor_rows})
        favorite_ids = [
            row["movie_id"] for row in feedback if row["movie_id"] not in blocked
            and (row["is_favorite"] or (row["rating"] is not None and row["rating"] >= 4))
        ]
        history = movies_for_ids(conn, favorite_ids)
        if persona is not None:
            user = find_persona_user(conn, persona)
            if user is None or user["user_idx"] is None:
                raise HTTPException(409, "The active Persona has no MovieLens model index")
            if body.include_test_hits:
                labels = labeled_items(conn, user["user_id"], "test")
                excluded.update(labels["train"])
                test_items = labels["test"]
            else:
                excluded.update(training_items(conn, user["user_id"]))
            history = (history + persona_seeds(conn, user["user_id"], favorite_ids + blocked))[:8]
        elif not history:
            watched = [row["movie_id"] for row in feedback if row["movie_id"] not in blocked
                       and row["watched_at"] and row["rating"] is None]
            nonpositive = [row["movie_id"] for row in feedback if row["rating"] is not None and row["rating"] < 4]
            history = (movies_for_ids(conn, watched[:8]) + implicit_seeds(conn, actor, blocked + nonpositive + watched))[:8]
            excluded.update(row["item_idx"] for row in history)
            excluded_ids.extend(row["movie_id"] for row in history)
        seed_indices = sorted({row["item_idx"] for row in anchors + history})
        spec = None
        if user or seed_indices or body.model_key:
            registry = require_online_model(find_model(conn, body.model_key), body.model_key)
            if user or seed_indices:
                spec = ModelSpec.from_registry(registry)

    snapshot = RecommendationSnapshot.model_validate({
        'mood': body.model_dump(include=set(DailyMood.model_fields)),
        'fallback_genres': body.genres or session.user.preferred_genres,
        'anchors': anchors, 'history': history, 'user': user,
        'excluded_indices': sorted(excluded), 'excluded_movie_ids': sorted(set(excluded_ids)),
        'test_items': sorted(test_items) if test_items is not None else None,
    })
    analysis = run_daily(pool, manager, snapshot, spec, context_ms=(perf_counter() - started) * 1000)
    analysis.result.run_id = uuid4()
    with pool.connection() as conn:
        insert_run(conn, actor, persona, snapshot, analysis)
    return analysis.result


@router.get('/me/recommendation-runs')
def recommendation_runs(
    pool: DatabasePool, session: RecommendationSession, page: PageNumber = 1, page_size: PageSize = 12,
) -> RunList:
    with pool.connection() as conn:
        rows, total = list_runs(conn, session.user.app_user_id, session.persona_id, page_size, (page - 1) * page_size)
    return RunList(items=rows, total=total, page=page, page_size=page_size)


def require_run(pool: DatabasePool, session: RecommendationSession, run_id: UUID) -> dict:
    with pool.connection() as conn:
        run = find_run(conn, session.user.app_user_id, session.persona_id, run_id)
    if run is None:
        raise HTTPException(404, 'Recommendation run not found')
    return run


@router.get('/me/recommendation-runs/{run_id}')
def recommendation_run(run_id: UUID, pool: DatabasePool, session: RecommendationSession) -> RunDetail:
    run = require_run(pool, session, run_id)
    return RunDetail(run_id=run['run_id'], created_at=run['created_at'], **run['analysis'])


@router.post('/me/recommendation-runs/{run_id}/compare')
def compare_recommendation_run(
    run_id: UUID, body: ReplayRequest, pool: DatabasePool, manager: Models, session: RecommendationSession,
) -> RunAnalysis:
    run = require_run(pool, session, run_id)
    snapshot = RecommendationSnapshot.model_validate(run['snapshot'])
    if not snapshot.can_run_model:
        raise HTTPException(409, 'The recorded recommendation has no MovieLens user or seed films')
    if body.model_key == (run['analysis'].get('model') or {}).get('key'):
        raise HTTPException(422, 'Select a different model from the recorded run')
    with pool.connection() as conn:
        spec = ModelSpec.from_registry(require_online_model(find_model(conn, body.model_key), body.model_key))
    return run_daily(pool, manager, snapshot, spec)
