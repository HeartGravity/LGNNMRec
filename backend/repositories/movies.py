from psycopg import Connection, sql

from ..schemas.movies import CatalogQuery


MOVIE_COLUMNS = sql.SQL("""
    movie_id, item_idx, title, original_title, movielens_title, release_year, genres,
    poster_url, alternate_poster_url, ml_rating_count, ml_avg_rating, popularity_score,
    backdrop_path, runtime_minutes, tmdb_rating, directors
""")


# Use the same TMDB identity checks as movie_display when exposing locale aliases.
MOVIE_LOCALES = sql.SQL("""
    LEFT JOIN LATERAL (
        SELECT NULLIF(btrim(zh.title), '') AS title_zh,
               NULLIF(btrim(en.title), '') AS title_en
        FROM lightgnn.movies AS film
        LEFT JOIN lightgnn.movie_metadata AS zh
          ON zh.provider = 'tmdb' AND zh.language = 'zh-CN' AND zh.fetch_status = 'ok'
          AND zh.provider_movie_id = coalesce(film.resolved_tmdb_id, film.tmdb_id)::text
          AND (film.imdb_id IS NULL OR zh.response_imdb_id = film.imdb_id
               OR (film.resolved_tmdb_id IS NULL AND zh.response_imdb_id IS NULL))
        LEFT JOIN lightgnn.movie_metadata AS en
          ON en.provider = 'tmdb' AND en.language = 'en-US' AND en.fetch_status = 'ok'
          AND en.provider_movie_id = coalesce(film.resolved_tmdb_id, film.tmdb_id)::text
          AND (film.imdb_id IS NULL OR en.response_imdb_id = film.imdb_id
               OR (film.resolved_tmdb_id IS NULL AND en.response_imdb_id IS NULL))
        WHERE film.movie_id = display.movie_id
    ) AS localized ON true
""")


MOVIE_ORDER = {
    "popular": "popularity_score DESC", "newest": "release_year DESC NULLS LAST, release_date DESC NULLS LAST",
    "title": "title ASC", "movie_id": "movie_id ASC",
    "rating": "ml_avg_rating DESC NULLS LAST, ml_rating_count DESC",
    "most_rated": "ml_rating_count DESC, ml_avg_rating DESC NULLS LAST",
    "combined_rating": "combined_rating DESC NULLS LAST, ml_rating_count DESC",
    "hidden_gems": "ml_avg_rating DESC, tmdb_rating DESC NULLS LAST, ml_rating_count DESC",
    "runtime_asc": "runtime_minutes ASC NULLS LAST, popularity_score DESC",
    "relevance": "popularity_score DESC",
}


def prefix_pattern(term: str) -> str:
    return term.strip().replace("!", "!!").replace("%", "!%").replace("_", "!_") + "%"


def contains_pattern(term: str) -> str:
    return "%" + prefix_pattern(term)


def catalog_page(conn: Connection, query: CatalogQuery) -> tuple[list[dict], int]:
    filters = []
    params = []
    term = (query.q or "").strip()
    if term:
        filters.append(sql.SQL("""(title ILIKE %s ESCAPE '!' OR original_title ILIKE %s ESCAPE '!'
                                     OR movielens_title ILIKE %s ESCAPE '!'
                                     OR localized.title_en ILIKE %s ESCAPE '!')"""))
        params.extend([contains_pattern(term)] * 4)
    for value, condition in (
        (query.genre, "genres @> ARRAY[%s]::text[]"), (query.year, "release_year = %s"),
        (query.year_min, "release_year >= %s"), (query.year_max, "release_year <= %s"),
        (query.has_year, "(release_year IS NOT NULL) = %s"),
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
    if query.sort == "combined_rating":
        filters.append(sql.SQL("ml_rating_count >= 100"))
    if query.sort == "hidden_gems":
        filters.append(sql.SQL("ml_avg_rating >= 3.85 AND ml_rating_count BETWEEN 100 AND 3000"))
    source = sql.SQL(" FROM lightgnn.movie_display AS display")
    where = sql.SQL(" WHERE ") + sql.SQL(" AND ").join(filters) if filters else sql.SQL("")
    count_source = source + MOVIE_LOCALES if term else source
    total = conn.execute(sql.SQL("SELECT count(*) AS total") + count_source + where, params).fetchone()["total"]
    order = sql.SQL(MOVIE_ORDER[query.sort])
    order_params = ()
    if term and query.sort == "relevance":
        order = sql.SQL("""
            CASE
                WHEN lower(%s) IN (lower(title), lower(original_title), lower(localized.title_en)) THEN 0
                WHEN title ILIKE %s ESCAPE '!' OR original_title ILIKE %s ESCAPE '!'
                  OR movielens_title ILIKE %s ESCAPE '!' OR localized.title_en ILIKE %s ESCAPE '!' THEN 1
                ELSE 2
            END, popularity_score DESC
        """)
        order_params = (term, *([prefix_pattern(term)] * 4))

    rows = conn.execute(
        sql.SQL("SELECT ") + MOVIE_COLUMNS + sql.SQL(""", localized.title_zh, localized.title_en,
            coalesce((ml_avg_rating * 2 + nullif(tmdb_rating, 0)) / 2, ml_avg_rating * 2) AS combined_rating
        """)
        + source + MOVIE_LOCALES + where
        + sql.SQL(" ORDER BY {}, movie_id LIMIT %s OFFSET %s").format(order),
        (*params, *order_params, query.page_size, (query.page - 1) * query.page_size),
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


def trending_movies(conn: Connection, limit: int) -> list[dict]:
    return conn.execute(
        sql.SQL("""
            WITH most_rated AS (
                SELECT movie_id, rating_count FROM lightgnn.movie_stats
                WHERE rating_count > 0
                ORDER BY rating_count DESC, movie_id
                LIMIT %s
            )
            SELECT {}, overview FROM most_rated JOIN lightgnn.movie_display USING (movie_id)
            ORDER BY most_rated.rating_count DESC, movie_id
        """).format(MOVIE_COLUMNS), (limit,),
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
        SELECT p.movie_id, m.item_idx, p.is_hidden, p.is_disliked, p.is_favorite, p.rating, p.watched_at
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
