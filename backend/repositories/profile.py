from threading import Lock

from psycopg import Connection, sql


def visible_history(actor: int, persona: int | None) -> tuple[sql.SQL, tuple]:
    if persona is not None:
        return sql.SQL("SELECT * FROM lightgnn.persona_movie_history(%s, %s)"), (actor, persona)
    return sql.SQL("""
        SELECT movie_id, rating, updated_at AS activity_at, watched_at, is_favorite, is_disliked
        FROM lightgnn.app_movie_preferences
        WHERE app_user_id = %s AND persona_app_user_id IS NULL AND NOT is_hidden
    """), (actor,)


def taste_movies(conn: Connection, actor: int, persona: int | None) -> list[dict]:
    history, params = visible_history(actor, persona)
    # Collapse views before joining feedback so repeat visits cannot multiply a film's rating.
    return conn.execute(sql.SQL("""
        WITH history AS ({}), monthly_views AS (
            SELECT v.movie_id, to_char(v.viewed_at AT TIME ZONE 'UTC', 'YYYY-MM') AS month,
                   count(*) AS visits, sum(v.dwell_seconds) AS dwell,
                   min(v.viewed_at) AS first_visit, max(v.viewed_at) AS last_visit
            FROM lightgnn.app_movie_views v
            WHERE v.app_user_id = %s AND v.persona_app_user_id IS NOT DISTINCT FROM %s
              AND NOT EXISTS (
                  SELECT 1 FROM lightgnn.app_movie_preferences p WHERE p.is_hidden
                    AND p.app_user_id = v.app_user_id AND p.movie_id = v.movie_id
                    AND p.persona_app_user_id IS NOT DISTINCT FROM v.persona_app_user_id
              )
            GROUP BY v.movie_id, month
        ), views AS (
            SELECT movie_id, sum(visits)::bigint AS visits, sum(dwell)::bigint AS dwell,
                   jsonb_object_agg(month, visits) AS view_months,
                   min(first_visit) AS first_visit, max(last_visit) AS last_visit
            FROM monthly_views GROUP BY movie_id
        )
        SELECT movie_id, m.title, m.release_year, m.genres, m.runtime_minutes, m.directors, m.cast_names,
               m.poster_url, m.alternate_poster_url, m.ml_rating_count,
               h.rating, h.activity_at, h.watched_at, h.is_favorite, h.is_disliked,
               coalesce(v.visits, 0) AS visits, coalesce(v.dwell, 0) AS dwell, v.view_months,
               least(h.activity_at, v.first_visit) AS first_at, greatest(h.activity_at, v.last_visit) AS last_at
        FROM history h FULL JOIN views v USING (movie_id)
        JOIN lightgnn.movie_display m USING (movie_id)
        ORDER BY movie_id
    """).format(history), (*params, actor, persona)).fetchall()


class CatalogRatingMean:
    """Share the exact mean of the immutable MovieLens ratings for this app's lifetime."""

    def __init__(self):
        self._lock = Lock()
        self._loaded = False
        self._mean = None

    def get(self, conn: Connection) -> float | None:
        with self._lock:
            if not self._loaded:
                self._mean = conn.execute("SELECT avg(rating)::float8 AS mean FROM lightgnn.ratings").fetchone()["mean"]
                self._loaded = True
            return self._mean
