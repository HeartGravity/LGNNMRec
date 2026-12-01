from psycopg import Connection, sql

from ..schemas.movies import CatalogQuery


MOVIE_COLUMNS = sql.SQL("""
    movie_id, item_idx, title, original_title, movielens_title, release_year, genres,
    poster_url, alternate_poster_url, ml_rating_count, ml_avg_rating, popularity_score,
    backdrop_path, runtime_minutes, tmdb_rating, directors
""")


MOVIE_ORDER = {
    "popular": "popularity_score DESC", "newest": "release_year DESC NULLS LAST",
    "title": "title ASC", "movie_id": "movie_id ASC",
    "rating": "ml_avg_rating DESC NULLS LAST, ml_rating_count DESC",
    "hidden_gems": "ml_avg_rating DESC, tmdb_rating DESC NULLS LAST, ml_rating_count DESC",
    "runtime_asc": "runtime_minutes ASC NULLS LAST, popularity_score DESC",
}


def contains_pattern(term: str) -> str:
    return "%" + term.strip().replace("!", "!!").replace("%", "!%").replace("_", "!_") + "%"


def catalog_page(conn: Connection, query: CatalogQuery) -> tuple[list[dict], int]:
    filters = []
    params = []
    if query.q and query.q.strip():
        filters.append(sql.SQL("""(title ILIKE %s ESCAPE '!' OR original_title ILIKE %s ESCAPE '!'
                                     OR movielens_title ILIKE %s ESCAPE '!')"""))
        params.extend([contains_pattern(query.q)] * 3)
    for value, condition in (
        (query.genre, "genres @> ARRAY[%s]::text[]"), (query.year, "release_year = %s"),
        (query.year_min, "release_year >= %s"), (query.year_max, "release_year <= %s"),
        (query.min_runtime, "runtime_minutes >= %s"), (query.max_runtime, "runtime_minutes <= %s"),
        (query.min_rating, "ml_avg_rating >= %s"),
        (query.has_poster, "(coalesce(poster_url, alternate_poster_url) IS NOT NULL) = %s"),
        (query.has_backdrop, "(NULLIF(trim(backdrop_path), '') IS NOT NULL) = %s"),
    ):
        if value is not None:
            filters.append(sql.SQL(condition))
            params.append(value)
    if query.director:
        filters.append(sql.SQL("EXISTS (SELECT 1 FROM unnest(directors) AS d WHERE d ILIKE %s ESCAPE '!')"))
        params.append(contains_pattern(query.director))
    if query.model_only:
        filters.append(sql.SQL("item_idx IS NOT NULL"))
    if query.sort == "rating":
        filters.append(sql.SQL("ml_rating_count >= 50"))
    if query.sort == "hidden_gems":
        filters.append(sql.SQL("ml_avg_rating >= 3.85 AND ml_rating_count BETWEEN 100 AND 3000"))
    source = sql.SQL(" FROM lightgnn.movie_display")
    if filters:
        source += sql.SQL(" WHERE ") + sql.SQL(" AND ").join(filters)
    total = conn.execute(sql.SQL("SELECT count(*) AS total") + source, params).fetchone()["total"]
    rows = conn.execute(
        sql.SQL("SELECT ") + MOVIE_COLUMNS + source
        + sql.SQL(" ORDER BY {}, movie_id LIMIT %s OFFSET %s").format(sql.SQL(MOVIE_ORDER[query.sort])),
        (*params, query.page_size, (query.page - 1) * query.page_size),
    ).fetchall()
    return rows, total


def genre_neighbors(conn: Connection, movie_id: int, genres: list[str], limit: int) -> list[dict]:
    known_genres = sorted({genre for genre in genres if genre and genre != "(no genres listed)"})
    return conn.execute(
        sql.SQL("""
            WITH candidates AS (
                SELECT m.movie_id, overlap.shared, overlap.genre_count,
                coalesce(s.train_popularity_score, 0) AS popularity
                FROM lightgnn.movies m LEFT JOIN lightgnn.movie_stats s USING (movie_id)
                CROSS JOIN LATERAL (
                    SELECT count(DISTINCT g) AS genre_count,
                           count(DISTINCT g) FILTER (WHERE g = ANY(%s::text[])) AS shared
                    FROM unnest(m.genres) AS g WHERE g <> '(no genres listed)'
                ) overlap
                WHERE m.movie_id <> %s
            ), ranked AS (
                SELECT movie_id, popularity, coalesce(shared::float8 / nullif(genre_count + %s - shared, 0), 0) AS similarity_score
                FROM candidates ORDER BY similarity_score DESC, popularity DESC, movie_id LIMIT %s
            )
            SELECT {}, similarity_score FROM ranked JOIN lightgnn.movie_display USING (movie_id)
            ORDER BY similarity_score DESC, popularity DESC, movie_id
        """).format(MOVIE_COLUMNS), (known_genres, movie_id, len(known_genres), limit),
    ).fetchall()


def trending_movies(conn: Connection) -> list[dict]:
    return conn.execute(
        sql.SQL("""
            WITH most_rated AS (
                SELECT movie_id FROM lightgnn.movie_stats
                WHERE rating_count > 0
                ORDER BY rating_count DESC, movie_id
                LIMIT 100
            )
            SELECT {} FROM most_rated JOIN lightgnn.movie_display USING (movie_id)
            WHERE poster_url IS NOT NULL OR alternate_poster_url IS NOT NULL
            ORDER BY random()
            LIMIT 18
        """).format(MOVIE_COLUMNS)
    ).fetchall()


def movies_by_item_index(conn: Connection, indices: list[int]) -> dict[int, dict]:
    if not indices:
        return {}
    rows = conn.execute(
        sql.SQL("SELECT {} FROM lightgnn.movie_display WHERE item_idx = ANY(%s)").format(MOVIE_COLUMNS),
        (indices,),
    )
    return {row["item_idx"]: row for row in rows}


def movie_feedback(conn: Connection, app_user_id: int, persona_id: int | None) -> list[dict]:
    return conn.execute(
        """
        SELECT p.movie_id, m.item_idx, p.is_hidden, p.is_disliked, p.is_favorite, p.rating
        FROM lightgnn.app_movie_preferences AS p
        JOIN lightgnn.movies AS m USING (movie_id)
        WHERE p.app_user_id = %s AND p.persona_app_user_id IS NOT DISTINCT FROM %s
        """,
        (app_user_id, persona_id),
    ).fetchall()


def popular_movies(conn: Connection, genres: list[str], exclude: list[int], limit: int) -> list[dict]:
    return conn.execute(
        sql.SQL("""
            WITH candidates AS (
                SELECT m.movie_id, (m.genres && %s::text[]) AS genre_match,
                       s.train_popularity_score, s.train_interaction_count
                FROM lightgnn.movie_stats AS s
                JOIN lightgnn.movies AS m USING (movie_id)
                WHERE s.train_interaction_count > 0 AND NOT (m.movie_id = ANY(%s::integer[]))
                ORDER BY genre_match DESC, train_popularity_score DESC, train_interaction_count DESC, m.movie_id
                LIMIT %s
            )
            SELECT {}
            FROM lightgnn.movie_display AS movie JOIN candidates AS c USING (movie_id)
            ORDER BY c.genre_match DESC, c.train_popularity_score DESC, c.train_interaction_count DESC, movie_id
        """).format(MOVIE_COLUMNS),
        (genres, exclude, limit),
    ).fetchall()
