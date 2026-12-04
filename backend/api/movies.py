from time import perf_counter
from typing import Annotated, Literal

from fastapi import APIRouter, HTTPException, Query
from psycopg import sql

from ..core.database import Database, DatabasePool
from ..inference.engine import ModelSpec, ModelUnavailable
from ..repositories.models import find_model
from ..repositories.movies import MOVIE_LOCALES, catalog_page, genre_neighbors, movies_by_item_index, trending_movies
from ..schemas.common import Page
from ..schemas.movies import CatalogMovie, CatalogQuery, MovieDetail, MovieId, SimilarMovie, SimilarMovies, TrendingMovie
from ..schemas.recommendations import ModelChoice
from .model_dependencies import Models, require_online_model


router = APIRouter(prefix="/movies", tags=["movies"])


@router.get("")
def list_movies(conn: Database, query: Annotated[CatalogQuery, Query()]) -> Page[CatalogMovie]:
    rows, total = catalog_page(conn, query)
    return Page[CatalogMovie](items=rows, page=query.page, page_size=query.page_size, total=total)


def catalog_genres(conn: Database) -> list[str]:
    rows = conn.execute("SELECT DISTINCT unnest(genres) AS genre FROM lightgnn.movies ORDER BY genre")
    return [row["genre"] for row in rows]


@router.get("/genres")
def list_genres(conn: Database) -> list[str]:
    return catalog_genres(conn)


@router.get("/trending")
def list_trending_movies(conn: Database, limit: Literal["10", "20"] = "10") -> list[TrendingMovie]:
    return trending_movies(conn, int(limit))


@router.get("/{movie_id}")
def movie_detail(movie_id: MovieId, conn: Database) -> MovieDetail:
    row = conn.execute(
        sql.SQL("SELECT display.*, localized.* FROM lightgnn.movie_display AS display")
        + MOVIE_LOCALES + sql.SQL(" WHERE display.movie_id = %s"),
        (movie_id,),
    ).fetchone()
    if row is None:
        raise HTTPException(404, "Movie not found")
    return MovieDetail.model_validate(row)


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
