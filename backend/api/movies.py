from typing import Annotated, Literal

from fastapi import APIRouter, HTTPException, Query
from psycopg import sql

from ..core.database import Database
from ..repositories.movies import MOVIE_COLUMNS, trending_movies
from ..schemas.common import Page, PageNumber, PageSize
from ..schemas.movies import Genre, MovieDetail, MovieId, MovieSummary


router = APIRouter(prefix="/movies", tags=["movies"])
MovieSort = Literal["popular", "newest", "title", "movie_id"]
MOVIE_ORDER = {
    "popular": "popularity_score DESC, movie_id ASC",
    "newest": "release_year DESC NULLS LAST, movie_id ASC",
    "title": "title ASC, movie_id ASC",
    "movie_id": "movie_id ASC",
}


@router.get("")
def list_movies(
    conn: Database,
    q: Annotated[str | None, Query(max_length=120, pattern=r"^[^\x00]*$")] = None,
    genre: Genre | None = None,
    year: Annotated[int | None, Query(ge=1870, le=2100)] = None,
    model_only: bool = False,
    sort: MovieSort = "popular",
    page: PageNumber = 1,
    page_size: PageSize = 20,
) -> Page[MovieSummary]:
    filters = []
    params = []
    if q and q.strip():
        term = q.strip().replace("!", "!!").replace("%", "!%").replace("_", "!_")
        pattern = f"%{term}%"
        filters.append(sql.SQL("""(
            title ILIKE %s ESCAPE '!' OR original_title ILIKE %s ESCAPE '!'
            OR movielens_title ILIKE %s ESCAPE '!'
        )"""))
        params.extend((pattern, pattern, pattern))
    if genre is not None:
        filters.append(sql.SQL("genres @> ARRAY[%s]::text[]"))
        params.append(genre)
    if year is not None:
        filters.append(sql.SQL("release_year = %s"))
        params.append(year)
    if model_only:
        filters.append(sql.SQL("item_idx IS NOT NULL"))

    source = sql.SQL(" FROM lightgnn.movie_display")
    if filters:
        source += sql.SQL(" WHERE ") + sql.SQL(" AND ").join(filters)
    total = conn.execute(sql.SQL("SELECT count(*) AS total") + source, params).fetchone()["total"]
    rows = conn.execute(
        sql.SQL("SELECT ") + MOVIE_COLUMNS + source
        + sql.SQL(" ORDER BY {} LIMIT %s OFFSET %s").format(sql.SQL(MOVIE_ORDER[sort])),
        (*params, page_size, (page - 1) * page_size),
    ).fetchall()
    return Page[MovieSummary](items=rows, page=page, page_size=page_size, total=total)


def catalog_genres(conn: Database) -> list[str]:
    rows = conn.execute("SELECT DISTINCT unnest(genres) AS genre FROM lightgnn.movies ORDER BY genre")
    return [row["genre"] for row in rows]


@router.get("/genres")
def list_genres(conn: Database) -> list[str]:
    return catalog_genres(conn)


@router.get("/trending")
def list_trending_movies(conn: Database) -> list[MovieSummary]:
    return trending_movies(conn)


@router.get("/{movie_id}")
def movie_detail(movie_id: MovieId, conn: Database) -> MovieDetail:
    row = conn.execute(
        "SELECT * FROM lightgnn.movie_display WHERE movie_id = %s",
        (movie_id,),
    ).fetchone()
    if row is None:
        raise HTTPException(404, "Movie not found")
    return MovieDetail.model_validate(row)
