from time import perf_counter
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException
from psycopg import Connection

from ..core.authentication import Session, get_session_with_pool
from ..core.database import DatabasePool
from ..inference.engine import ModelSpec, ModelUnavailable
from ..repositories.dataset import find_dataset_user, find_persona_user, training_items
from ..repositories.models import find_model
from ..repositories.movies import movie_feedback, movies_by_item_index, popular_movies
from ..schemas.common import DatasetUserId, DatasetUserIndex
from ..schemas.movies import MovieSummary
from ..schemas.recommendations import ModelChoice, RankedMovie, Recommendation, TopK
from .model_dependencies import Models, require_online_model


router = APIRouter(tags=["recommendations"])
RecommendationSession = Annotated[Session, Depends(get_session_with_pool)]


def with_movie_details(pool: DatabasePool, ranking: list[tuple[int, float]]) -> list[RankedMovie]:
    indices = [index for index, _ in ranking]
    with pool.connection() as conn:
        movies = movies_by_item_index(conn, indices)
    if len(movies) != len(indices):
        raise ModelUnavailable("Model results are missing item_idx mappings in PostgreSQL")
    return [
        RankedMovie(rank=rank, score=score, movie=MovieSummary.model_validate(movies[index]))
        for rank, (index, score) in enumerate(ranking, start=1)
    ]


def recommend_indexed(
    pool: DatabasePool, manager: Models, spec: ModelSpec, user: dict, excluded: set[int], top_k: int
) -> Recommendation:
    model = manager.get(spec)
    started = perf_counter()
    ranking = model.recommend_user(user["user_idx"], excluded, top_k)
    latency = (perf_counter() - started) * 1000
    return Recommendation(
        strategy="dataset", model_key=spec.key, **user, top_k=top_k, inference_ms=latency,
        items=with_movie_details(pool, ranking),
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
    if (user_id is None) == (user_idx is None):
        raise HTTPException(422, "Provide exactly one of user_id or user_idx")
    with pool.connection() as conn:
        user = find_dataset_user(conn, user_id=user_id, user_idx=user_idx)
        if user is None:
            raise HTTPException(404, "MovieLens user not found")
        if user["user_idx"] is None:
            raise HTTPException(422, "This MovieLens user has no model index")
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
) -> Recommendation:
    with pool.connection() as conn:
        feedback = movie_feedback(conn, session.user.app_user_id, session.persona_id)
        excluded = {row["item_idx"] for row in feedback if row["item_idx"] is not None}
        if session.persona_id is not None:
            user = find_persona_user(conn, session.persona_id)
            if user is None or user["user_idx"] is None:
                raise HTTPException(409, "The active Persona has no MovieLens model index")
            spec = ModelSpec.from_registry(require_online_model(find_model(conn, model_key), model_key))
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
        return recommend_indexed(pool, manager, spec, user, excluded, top_k)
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
