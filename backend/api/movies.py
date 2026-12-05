from time import perf_counter
from typing import Annotated, Literal

from fastapi import APIRouter, HTTPException, Query
from psycopg import sql
from pydantic import TypeAdapter

from ..core.catalog_cache import PublicCatalogCache
from ..core.database import DatabasePool
from ..inference.engine import ModelSpec, ModelUnavailable
from ..repositories.models import find_model
from ..repositories.movies import MOVIE_LOCALES, catalog_page, genre_neighbors, movies_by_item_index, trending_movies
from ..schemas.common import Page
from ..schemas.movies import CatalogMovie, CatalogQuery, MovieDetail, MovieId, SimilarMovie, SimilarMovies, TrendingMovie
from ..schemas.recommendations import ModelChoice
from .model_dependencies import Models, require_online_model


router = APIRouter(prefix="/movies", tags=["movies"])
CATALOG_PAGE = TypeAdapter(Page[CatalogMovie])
CATALOG_GENRES = TypeAdapter(list[str])
TRENDING_MOVIES = TypeAdapter(list[TrendingMovie])
MOVIE_DETAIL = TypeAdapter(MovieDetail)


@router.get("")
def list_movies(pool: DatabasePool, cache: PublicCatalogCache, query: Annotated[CatalogQuery, Query()]) -> Page[CatalogMovie]:
    def load():
        with pool.connection() as conn:
            rows, total = catalog_page(conn, query)
        return Page[CatalogMovie](items=rows, page=query.page, page_size=query.page_size, total=total)

    if query.q or query.director or query.page > 10:
        return load()
    return cache.get_or_load("page", query.model_dump(mode="json"), 90, CATALOG_PAGE, load)


@router.get("/genres")
def list_genres(pool: DatabasePool, cache: PublicCatalogCache) -> list[str]:
    def load():
        with pool.connection() as conn:
            rows = conn.execute("SELECT DISTINCT unnest(genres) AS genre FROM lightgnn.movies ORDER BY genre").fetchall()
        return [row["genre"] for row in rows]

    return cache.get_or_load("genres", None, 900, CATALOG_GENRES, load)


@router.get("/trending")
def list_trending_movies(pool: DatabasePool, cache: PublicCatalogCache, limit: Literal["10", "20"] = "10") -> list[TrendingMovie]:
    def load():
        with pool.connection() as conn:
            rows = trending_movies(conn, int(limit))
        return TRENDING_MOVIES.validate_python(rows)

    return cache.get_or_load("trending", limit, 180, TRENDING_MOVIES, load)


@router.get("/{movie_id}")
def movie_detail(movie_id: MovieId, pool: DatabasePool, cache: PublicCatalogCache) -> MovieDetail:
    def load():
        with pool.connection() as conn:
            row = conn.execute(
                sql.SQL("SELECT display.*, localized.* FROM lightgnn.movie_display AS display")
                + MOVIE_LOCALES + sql.SQL(" WHERE display.movie_id = %s"),
                (movie_id,),
            ).fetchone()
        if row is None:
            raise HTTPException(404, "Movie not found")
        return MovieDetail.model_validate(row)

    return cache.get_or_load("detail", movie_id, 300, MOVIE_DETAIL, load)


@router.get("/{movie_id}/similar")
def similar_movies(
    movie_id: MovieId, pool: DatabasePool, manager: Models,
    model_key: ModelChoice = None, top_k: Annotated[int, Query(ge=1, le=30)] = 12,
) -> SimilarMovies:
    with pool.connection() as conn:
        movie = conn.execute("SELECT item_idx, genres FROM lightgnn.movies WHERE movie_id = %s", (movie_id,)).fetchone()
        if movie is None:
            raise HTTPException(404, "Movie not found")
        if movie["item_idx"] is None:
            if model_key is not None:
                require_online_model(find_model(conn, model_key), model_key)
            rows = genre_neighbors(conn, movie_id, movie["genres"], top_k)
            return SimilarMovies(
                movie_id=movie_id, source="genre_fallback", model_key=None, top_k=top_k, inference_ms=None,
                items=[SimilarMovie(rank=i, movie=row, similarity_score=row["similarity_score"])
                       for i, row in enumerate(rows, 1)],
            )
        spec = ModelSpec.from_registry(require_online_model(find_model(conn, model_key), model_key))
    model = manager.get(spec)
    started = perf_counter()
    ranking = model.similar_items(movie["item_idx"], top_k)
    elapsed = (perf_counter() - started) * 1000
    with pool.connection() as conn:
        cards = movies_by_item_index(conn, [idx for idx, _ in ranking])
    if len(cards) != len(ranking):
        raise ModelUnavailable("Similar items are missing movie mappings in PostgreSQL")
    return SimilarMovies(
        movie_id=movie_id, source="model", model_key=spec.key, top_k=top_k, inference_ms=elapsed,
        items=[SimilarMovie(rank=i, similarity_score=score, movie=cards[idx])
               for i, (idx, score) in enumerate(ranking, 1)],
    )
