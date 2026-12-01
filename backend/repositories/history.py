from psycopg import Connection, sql

from ..schemas.history import TimelineFilter
from .profile import visible_history


INTERACTION_EVENT = sql.SQL("""
    SELECT h.movie_id, 'interaction'::text AS kind, NULL::bigint AS view_id,
           h.activity_at AS event_at, h.rating, h.watched_at, h.is_favorite, h.is_disliked,
           p.movie_id IS NOT NULL AS has_override, p.rating AS override_rating,
           false AS is_hidden, NULL::integer AS dwell_seconds
    FROM visible AS h LEFT JOIN prefs AS p USING (movie_id)
""")
VIEW_EVENT = sql.SQL("""
    SELECT v.movie_id, 'view'::text AS kind, v.view_id, v.viewed_at AS event_at,
           NULL::numeric AS rating, NULL::timestamptz AS watched_at, false AS is_favorite, false AS is_disliked,
           false AS has_override, NULL::numeric AS override_rating,
           false AS is_hidden, v.dwell_seconds
    FROM lightgnn.app_movie_views AS v
    WHERE v.app_user_id = %s AND v.persona_app_user_id IS NOT DISTINCT FROM %s
      AND NOT EXISTS (SELECT 1 FROM prefs p WHERE p.movie_id = v.movie_id AND p.is_hidden)
""")
HIDDEN_EVENT = sql.SQL("""
    SELECT p.movie_id, 'interaction'::text AS kind, NULL::bigint AS view_id, p.updated_at AS event_at,
           coalesce(p.rating, r.rating) AS rating, p.watched_at, p.is_favorite, p.is_disliked,
           true AS has_override, p.rating AS override_rating, true AS is_hidden, NULL::integer AS dwell_seconds
    FROM prefs AS p
    JOIN lightgnn.app_users persona ON persona.app_user_id = %s AND persona.account_type = 'dataset_persona'
    JOIN lightgnn.ratings r ON r.user_id = persona.bound_ml_user_id AND r.movie_id = p.movie_id
    WHERE p.is_hidden
""")
FILTERS = {
    "favorites": sql.SQL(" WHERE NOT h.is_disliked AND (h.is_favorite OR h.rating >= 4)"),
    "negative": sql.SQL(" WHERE h.is_disliked OR (NOT h.is_favorite AND h.rating <= 2)"),
}
EVENT_ORDER = sql.SQL("event_at DESC, kind DESC, movie_id DESC, view_id DESC NULLS LAST")


def timeline_page(
    conn: Connection, actor: int, persona: int | None, selection: TimelineFilter, limit: int, offset: int,
) -> tuple[list[dict], int]:
    if selection == "hidden" and persona is None:
        return [], 0

    ctes = sql.SQL("""
        WITH prefs AS (
            SELECT movie_id, rating, watched_at, is_favorite, is_disliked, is_hidden, updated_at
            FROM lightgnn.app_movie_preferences
            WHERE app_user_id = %s AND persona_app_user_id IS NOT DISTINCT FROM %s
        )
    """)
    params = (actor, persona)
    if selection == "hidden":
        events = HIDDEN_EVENT
        params += (persona,)
    elif selection == "views":
        events = VIEW_EVENT
        params += (actor, persona)
    else:
        visible, visible_params = visible_history(actor, persona)
        ctes += sql.SQL(", visible AS ({})").format(visible)
        params += visible_params
        events = INTERACTION_EVENT + FILTERS.get(selection, sql.SQL(""))
        if selection == "all":
            events += sql.SQL(" UNION ALL ") + VIEW_EVENT
            params += (actor, persona)

    source = ctes + sql.SQL(", events AS ({})").format(events)
    total = conn.execute(source + sql.SQL(" SELECT count(*) AS total FROM events"), params).fetchone()["total"]
    if not total or offset >= total:
        return [], total

    rows = conn.execute(
        source + sql.SQL("""
            , page AS (SELECT * FROM events ORDER BY {} LIMIT %s OFFSET %s)
            SELECT m.*, p.kind, p.view_id, p.event_at, p.rating, p.watched_at, p.is_favorite, p.is_disliked,
                   p.has_override, p.override_rating, p.is_hidden, p.dwell_seconds
            FROM page AS p JOIN lightgnn.movie_display AS m USING (movie_id)
            ORDER BY {}
        """).format(EVENT_ORDER, EVENT_ORDER),
        (*params, limit, offset),
    ).fetchall()
    return rows, total
