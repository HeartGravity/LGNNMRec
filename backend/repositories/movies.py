from psycopg import Connection, sql


MOVIE_COLUMNS = sql.SQL("""
    movie_id, item_idx, title, original_title, movielens_title, release_year, genres,
    poster_url, alternate_poster_url, ml_rating_count, ml_avg_rating, popularity_score
""")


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
