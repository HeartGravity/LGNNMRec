from time import perf_counter

from psycopg_pool import ConnectionPool

from ..repositories.daily import daily_overviews, daily_popular_movies
from ..repositories.movies import movies_by_item_index
from ..schemas.recommendation_runs import (
    CandidateScore, LayerMeasurement, RecommendationSnapshot, RunAnalysis, RunContext, RunModel, RunTimings,
)
from ..schemas.recommendations import DailyRecommendation, DailyScore, TestEvaluation
from .daily import rerank_daily
from .engine import ModelSpec, ModelUnavailable
from .manager import ModelManager


def run_daily(
    pool: ConnectionPool, manager: ModelManager, snapshot: RecommendationSnapshot, spec: ModelSpec | None,
    *, context_ms: float | None = None,
) -> RunAnalysis:
    started = perf_counter()
    pool_size, top_k = 200, 20
    display_limit = top_k + 1
    anchors = [film.model_dump() for film in snapshot.anchors]
    history = [film.model_dump() for film in snapshot.history]
    seed_indices = sorted({film.item_idx for film in snapshot.anchors + snapshot.history})
    excluded = set(snapshot.excluded_indices)
    mood, user = snapshot.mood, snapshot.user
    model = None
    state = None
    prep_ms = inference_ms = None
    ranking = []
    layers: list[LayerMeasurement] = []

    def measure_layer(layer: int, elapsed_ms: float, vector_norm: float):
        layers.append(LayerMeasurement(layer=layer, elapsed_ms=elapsed_ms, vector_norm=vector_norm))

    if spec is not None:
        prep_started = perf_counter()
        model, state = manager.get_with_state(spec)
        rank_started = perf_counter()
        prep_ms = (rank_started - prep_started) * 1000
        ranking = (model.recommend_user(user.user_idx, excluded, pool_size) if user
                   else model.recommend_new_user(seed_indices, excluded, pool_size, on_layer=measure_layer)) or []
        inference_ms = (perf_counter() - rank_started) * 1000

    lookup_started = perf_counter()
    with pool.connection() as conn:
        if ranking:
            detailed = movies_by_item_index(conn, [index for index, _ in ranking])
            if len(detailed) != len(ranking):
                raise ModelUnavailable('Model results are missing item_idx mappings in PostgreSQL')
            candidates = [(detailed[index], score) for index, score in ranking]
        else:
            fallback_mood = mood.model_copy(update={'genres': snapshot.fallback_genres})
            rows = daily_popular_movies(conn, fallback_mood, snapshot.excluded_movie_ids, pool_size)
            candidates = [(row, row['audience_score']) for row in rows]
        reserve = []
        if ranking and len(candidates) < display_limit and not user:
            reserve = daily_popular_movies(
                conn, mood, snapshot.excluded_movie_ids + [movie['movie_id'] for movie, _ in candidates],
                display_limit - len(candidates),
            )
    rerank_started = perf_counter()
    evidence: dict[int, DailyScore] = {}
    items = rerank_daily(candidates, mood, display_limit, model if ranking else None, anchors, history[:8], evidence=evidence)
    reserve_candidates = [(row, row['audience_score']) for row in reserve]
    if reserve_candidates:
        extra = rerank_daily(
            reserve_candidates, mood, display_limit - len(items), evidence=evidence, candidate_offset=len(candidates),
        )
        for entry in extra:
            entry.rank += len(items)
        items.extend(extra)
    replacement = items.pop() if len(items) > top_k else None
    output_started = perf_counter()
    rerank_ms = (output_started - rerank_started) * 1000

    comparison = None
    if snapshot.test_items is not None:
        test_items = set(snapshot.test_items)
        for entry in items:
            entry.hit = entry.movie.item_idx in test_items
        if replacement:
            replacement.hit = replacement.movie.item_idx in test_items
        hits = sum(entry.hit is True for entry in items)
        comparison = TestEvaluation(
            cutoff=top_k, evaluated_items=len(items), relevant_count=len(test_items),
            hits=hits, hit_at_k=bool(hits) if test_items else None,
        )
    if items:
        featured = items[:5]
        with pool.connection() as conn:
            overviews = daily_overviews(conn, [item.movie.movie_id for item in featured])
        for item in featured:
            item.overview = overviews.get(item.movie.movie_id)

    finished = perf_counter()
    strategy = ('dataset' if user else 'cold_start_graph') if ranking else 'popular'
    return RunAnalysis(
        context=RunContext(
            mood=mood, fallback_genres=snapshot.fallback_genres, anchors=snapshot.anchors, history=snapshot.history,
            indexed_user=user is not None, excluded_count=len(excluded), comparable=snapshot.can_run_model,
        ),
        model=RunModel(
            key=spec.key, artifact_sha256=spec.sha256, layers=spec.layers, embedding_dim=spec.dim,
            aggregation=spec.aggregation, residual=spec.residual,
        ) if spec else None,
        model_state=state, fallback=None if ranking else 'empty_model_result' if spec else 'no_seeds', layers=layers,
        timings=RunTimings(
            context_ms=context_ms, preparation_ms=prep_ms,
            artifact_load_ms=model.artifact_load_ms if model and state == 'loaded' else None,
            propagation_ms=model.propagation_ms if model and state == 'loaded' else None,
            inference_ms=inference_ms, candidate_lookup_ms=(rerank_started - lookup_started) * 1000,
            rerank_ms=rerank_ms, output_ms=(finished - output_started) * 1000, execution_ms=(finished - started) * 1000,
        ),
        result=DailyRecommendation(
            strategy=strategy, model_key=spec.key if ranking and spec else None,
            **(user.model_dump() if user else {}), inference_ms=inference_ms if ranking else None,
            rerank_ms=rerank_ms, seed_count=len(seed_indices), top_k=top_k, candidate_count=len(candidates) + len(reserve),
            items=items, reserve=replacement, test_evaluation=comparison,
        ),
        candidates=[CandidateScore(movie_id=movie['movie_id'], score=score) for movie, score in candidates + reserve_candidates],
        scores=evidence,
    )
