from psycopg import Connection, sql

from ..schemas.recommendations import ERAS, RUNTIMES, DailyMood
from .movies import MOVIE_COLUMNS
from .profile import visible_history


ANCHORS_PER_BATCH = 8
ANCHOR_POOL = 80


def mood_filter(mood: DailyMood) -> tuple[sql.SQL, list]:
    clauses = []
    params = []
    if mood.genres:
        clauses.append(sql.SQL("genres && %s::text[]"))
        params.append(mood.genres)
    for field, bounds in (("release_year", ERAS.get(mood.era)), ("runtime_minutes", RUNTIMES.get(mood.runtime))):
        if bounds is None:
            continue
        lower, upper = bounds
        if lower is not None:
            clauses.append(sql.SQL("{} >= %s").format(sql.Identifier(field)))
            params.append(lower)
        if upper is not None:
            clauses.append(sql.SQL("{} <= %s").format(sql.Identifier(field)))
            params.append(upper)
    return sql.SQL(" AND ").join(clauses) if clauses else sql.SQL("true"), params


def tuning_movies(conn: Connection, mood: DailyMood, batch: int | None) -> tuple[int, list[dict], int | None]:
    exact, params = mood_filter(mood)
    eligible = sql.SQL("FROM lightgnn.movie_display WHERE item_idx IS NOT NULL AND coalesce(poster_url, alternate_poster_url) IS NOT NULL")
    matched = conn.execute(sql.SQL("SELECT count(*) AS n ") + eligible + sql.SQL(" AND (") + exact + sql.SQL(")"), params).fetchone()["n"]
    if batch is None:
        return matched, [], None
    # The Bayesian prior keeps a handful of ratings from overwhelming the sample.
    rows = conn.execute(sql.SQL("""
        SELECT {}, coalesce(({}), false) AS exact_match
        {}
        ORDER BY exact_match DESC, (
            (coalesce(ml_avg_rating, 3.3) * ml_rating_count + 3.3 * 300) / (ml_rating_count + 300)
            + (0.55 - 0.42 * %s) * ln(1.0 + ml_rating_count) / 10
        ) DESC, movie_id
        LIMIT %s
    """).format(MOVIE_COLUMNS, exact, eligible), (*params, mood.exploration / 100, ANCHOR_POOL)).fetchall()
    batch_count = (len(rows) + ANCHORS_PER_BATCH - 1) // ANCHORS_PER_BATCH
    if not batch_count:
        return matched, [], None
    current = batch % batch_count
    start = current * ANCHORS_PER_BATCH
    return matched, rows[start:start + ANCHORS_PER_BATCH], (current + 1) % batch_count if batch_count > 1 else None


def daily_popular_movies(conn: Connection, mood: DailyMood, excluded: list[int], limit: int) -> list[dict]:
    exact, params = mood_filter(mood)
    return conn.execute(sql.SQL("""
        SELECT {}, (coalesce(ml_avg_rating, 3.3) * ml_rating_count + 3.3 * 350)
            / (ml_rating_count + 350) AS audience_score
        FROM lightgnn.movie_display
        WHERE ml_rating_count > 0 AND NOT (movie_id = ANY(%s))
        ORDER BY coalesce(({}), false) DESC, (genres && %s::text[]) DESC,
            audience_score DESC, ml_rating_count DESC, movie_id
        LIMIT %s
    """).format(MOVIE_COLUMNS, exact), (excluded, *params, mood.genres, limit)).fetchall()


def interaction_count(conn: Connection, actor: int, persona: int | None) -> int:
    history, params = visible_history(actor, persona)
    return conn.execute(sql.SQL("""
        SELECT count(*) AS n FROM (
            SELECT movie_id FROM ({}) AS history
            UNION SELECT movie_id FROM lightgnn.app_movie_preferences
                WHERE app_user_id = %s AND persona_app_user_id IS NOT DISTINCT FROM %s
            UNION SELECT movie_id FROM lightgnn.app_movie_views
                WHERE app_user_id = %s AND persona_app_user_id IS NOT DISTINCT FROM %s
        ) AS interactions
    """).format(history), (*params, actor, persona, actor, persona)).fetchone()["n"]


def movies_for_ids(conn: Connection, movie_ids: list[int]) -> list[dict]:
    return conn.execute(
        "SELECT movie_id, item_idx, title FROM lightgnn.movie_display WHERE movie_id = ANY(%s) AND item_idx IS NOT NULL",
        (movie_ids,),
    ).fetchall()


def daily_overviews(conn: Connection, movie_ids: list[int]) -> dict[int, str | None]:
    rows = conn.execute(
        "SELECT movie_id, overview FROM lightgnn.movie_display WHERE movie_id = ANY(%s)", (movie_ids,),
    ).fetchall()
    return {row["movie_id"]: row["overview"] for row in rows}


def implicit_seeds(conn: Connection, actor: int, excluded: list[int]) -> list[dict]:
    return conn.execute("""
        SELECT v.movie_id, m.item_idx, m.title
        FROM lightgnn.app_movie_views v JOIN lightgnn.movie_display m USING (movie_id)
        WHERE v.app_user_id = %s AND v.persona_app_user_id IS NULL
          AND m.item_idx IS NOT NULL AND NOT (v.movie_id = ANY(%s))
        GROUP BY v.movie_id, m.item_idx, m.title
        HAVING sum(v.dwell_seconds) >= 10
        ORDER BY sum(v.dwell_seconds) DESC, max(v.viewed_at) DESC, v.movie_id
        LIMIT 8
    """, (actor, excluded)).fetchall()


def persona_seeds(conn: Connection, user: int, excluded: list[int]) -> list[dict]:
    return conn.execute("""
        SELECT r.movie_id, m.item_idx, m.title
        FROM lightgnn.ratings r JOIN lightgnn.movie_display m USING (movie_id)
        WHERE r.user_id = %s AND r.model_split = 'train' AND r.rating >= 4
          AND m.item_idx IS NOT NULL AND NOT (r.movie_id = ANY(%s))
        ORDER BY r.rating DESC, r.rated_at DESC, r.movie_id
        LIMIT 8
    """, (user, excluded)).fetchall()
