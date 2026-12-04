from time import perf_counter
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Query
from psycopg import Connection

from ..core.authentication import CurrentSession, Session, get_session_with_pool
from ..core.database import Database, DatabasePool
from ..inference.daily import rerank_daily
from ..inference.engine import ModelSpec, ModelUnavailable
from ..repositories.daily import daily_overviews, daily_popular_movies, implicit_seeds, interaction_count, movies_for_ids, persona_seeds, tuning_movies
from ..repositories.dataset import find_persona_user, training_items
from ..repositories.evaluation import labeled_items
from ..repositories.models import find_model
from ..repositories.movies import movie_feedback, movies_by_item_index, popular_movies
from ..schemas.common import DatasetUserId, DatasetUserIndex
from ..schemas.movies import MovieSummary
from ..schemas.recommendations import (
    DailyRecommendation, DailyRequest, DailyTuning, DailyTuningQuery, ModelChoice, RankedMovie, Recommendation,
    TestEvaluation, TopK,
)
from .model_dependencies import Models, require_indexed_user, require_online_model


router = APIRouter(tags=["recommendations"])
RecommendationSession = Annotated[Session, Depends(get_session_with_pool)]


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
    conn: Database, session: CurrentSession, tuning: Annotated[DailyTuningQuery, Query()],
) -> DailyTuning:
    count, candidates, next_batch = tuning_movies(conn, tuning, tuning.batch)
    return DailyTuning(
        matched_count=count, candidates=candidates, next_batch=next_batch,
        interaction_count=interaction_count(conn, session.user.app_user_id, session.persona_id),
    )


@router.post("/me/recommendations")
def daily_recommendations(
    body: DailyRequest, pool: DatabasePool, manager: Models, session: RecommendationSession,
) -> DailyRecommendation:
    pool_size, top_k = 200, 20
    display_limit = top_k + 1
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

    model = None
    ranking = []
    latency = None
    if spec is not None:
        model = manager.get(spec)
        started = perf_counter()
        ranking = (model.recommend_user(user["user_idx"], excluded, pool_size) if user
                   else model.recommend_new_user(seed_indices, excluded, pool_size)) or []
        latency = (perf_counter() - started) * 1000

    with pool.connection() as conn:
        if ranking:
            detailed = movies_by_item_index(conn, [index for index, _ in ranking])
            if len(detailed) != len(ranking):
                raise ModelUnavailable("Model results are missing item_idx mappings in PostgreSQL")
            candidates = [(detailed[index], score) for index, score in ranking]
        else:
            popular_mood = body if body.genres else body.model_copy(update={"genres": session.user.preferred_genres})
            rows = daily_popular_movies(conn, popular_mood, excluded_ids, pool_size)
            candidates = [(row, row["audience_score"]) for row in rows]
        reserve = []
        if ranking and len(candidates) < display_limit and not user:
            reserve = daily_popular_movies(
                conn, body, excluded_ids + [movie["movie_id"] for movie, _ in candidates], display_limit - len(candidates),
            )

    started = perf_counter()
    items = rerank_daily(candidates, body, display_limit, model if ranking else None, anchors, history[:8])
    if reserve:
        extra = rerank_daily([(row, row["audience_score"]) for row in reserve], body, display_limit - len(items))
        for entry in extra:
            entry.rank += len(items)
        items.extend(extra)
    replacement = items.pop() if len(items) > top_k else None
    comparison = None
    if test_items is not None:
        for entry in items:
            entry.hit = entry.movie.item_idx in test_items
        if replacement:
            replacement.hit = replacement.movie.item_idx in test_items
        hits = sum(entry.hit is True for entry in items)
        comparison = TestEvaluation(
            cutoff=top_k, evaluated_items=len(items), relevant_count=len(test_items),
            hits=hits, hit_at_k=bool(hits) if test_items else None,
        )
    rerank_ms = (perf_counter() - started) * 1000
    if items:
        featured = items[:5]
        with pool.connection() as conn:
            overviews = daily_overviews(conn, [item.movie.movie_id for item in featured])
        for item in featured:
            item.overview = overviews.get(item.movie.movie_id)
    strategy = ("dataset" if user else "cold_start_graph") if ranking else "popular"
    return DailyRecommendation(
        strategy=strategy, model_key=spec.key if ranking and spec else None, **(user or {}),
        inference_ms=latency if ranking else None, rerank_ms=rerank_ms, seed_count=len(seed_indices),
        top_k=top_k, candidate_count=len(candidates) + len(reserve), items=items, reserve=replacement,
        test_evaluation=comparison,
    )
