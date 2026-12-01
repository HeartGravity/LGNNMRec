from fastapi import APIRouter, HTTPException, Response
from psycopg import sql

from ..core.authentication import CurrentSession
from ..core.database import Database
from ..repositories.dataset import find_dataset_user
from ..repositories.history import timeline_page
from ..repositories.profile import visible_history
from ..schemas.common import DatasetUserId, DatasetUserIndex, Page, PageNumber, PageSize
from ..schemas.history import (
    DatasetHistory,
    DatasetRating,
    DwellWrite,
    InteractionHistoryItem,
    MovieView,
    Preference,
    PreferenceDetail,
    PreferenceWrite,
    Split,
    TimelineEntry,
    TimelineFilter,
    ViewCreate,
    ViewId,
    ViewHistoryItem,
)
from ..schemas.movies import MovieId, MovieSummary


view_router = APIRouter(prefix="/movies", tags=["history"])
history_router = APIRouter(prefix="/me", tags=["history"])
dataset_router = APIRouter(prefix="/dataset", tags=["MovieLens dataset"])

VIEW_FIELDS = "view_id, movie_id, persona_app_user_id, viewed_at, dwell_seconds"
PREFERENCE_FIELDS = "movie_id, rating, is_favorite, is_disliked, watched_at, is_hidden, updated_at"
ACTOR_FILTER = sql.SQL("app_user_id = %s AND persona_app_user_id IS NOT DISTINCT FROM %s")


@view_router.post("/{movie_id}/views", status_code=201)
def record_view(
    movie_id: MovieId, conn: Database, session: CurrentSession, body: ViewCreate | None = None
) -> MovieView:
    if body is not None and "persona_app_user_id" in body.model_fields_set and body.persona_app_user_id != session.persona_id:
        raise HTTPException(409, "Viewing context changed")
    row = conn.execute(
        f"""
        INSERT INTO lightgnn.app_movie_views (app_user_id, persona_app_user_id, movie_id, dwell_seconds)
        SELECT %s, %s, movie_id, %s FROM lightgnn.movies WHERE movie_id = %s
        RETURNING {VIEW_FIELDS}
        """,
        (session.user.app_user_id, session.persona_id, body.dwell_seconds if body else None, movie_id),
    ).fetchone()
    if row is None:
        raise HTTPException(404, "Movie not found")
    return MovieView.model_validate(row)


@view_router.put("/{movie_id}/views/{view_id}", status_code=204)
def update_dwell(movie_id: MovieId, view_id: ViewId, body: DwellWrite, conn: Database, session: CurrentSession) -> Response:
    # The persisted view owns its original Persona. A trailing update after a session context switch still
    # goes to that row, and a different actor cannot update it.
    changed = conn.execute(
        """
        UPDATE lightgnn.app_movie_views SET dwell_seconds = greatest(dwell_seconds, %s)
        WHERE view_id = %s AND movie_id = %s AND app_user_id = %s
        """,
        (body.dwell_seconds, view_id, movie_id, session.user.app_user_id),
    )
    if not changed.rowcount:
        raise HTTPException(404, "View not found")
    return Response(status_code=204)


@history_router.get("/history/timeline")
def history_timeline(
    conn: Database, session: CurrentSession, filter: TimelineFilter = "all",
    page: PageNumber = 1, page_size: PageSize = 20,
) -> Page[TimelineEntry]:
    rows, total = timeline_page(
        conn, session.user.app_user_id, session.persona_id, filter, page_size, (page - 1) * page_size,
    )
    items = [TimelineEntry(movie=MovieSummary.model_validate(row), **row) for row in rows]
    return Page[TimelineEntry](items=items, page=page, page_size=page_size, total=total)


@history_router.get("/history/views")
def view_history(
    conn: Database, session: CurrentSession, page: PageNumber = 1, page_size: PageSize = 20
) -> Page[ViewHistoryItem]:
    source = sql.SQL("FROM lightgnn.app_movie_views WHERE ") + ACTOR_FILTER
    params = (session.user.app_user_id, session.persona_id)
    total = conn.execute(sql.SQL("SELECT count(*) AS total ") + source, params).fetchone()["total"]
    rows = conn.execute(
        sql.SQL("""
            WITH page AS (
                SELECT {} {}
                ORDER BY viewed_at DESC, view_id DESC LIMIT %s OFFSET %s
            )
            SELECT p.view_id, p.persona_app_user_id, p.viewed_at, p.dwell_seconds, m.*
            FROM page AS p JOIN lightgnn.movie_display AS m USING (movie_id)
            ORDER BY p.viewed_at DESC, p.view_id DESC
        """).format(sql.SQL(VIEW_FIELDS), source),
        (*params, page_size, (page - 1) * page_size),
    ).fetchall()
    items = [ViewHistoryItem(movie=MovieSummary.model_validate(row), **row) for row in rows]
    return Page[ViewHistoryItem](items=items, page=page, page_size=page_size, total=total)


def require_movie(conn: Database, movie_id: int) -> None:
    if conn.execute("SELECT 1 FROM lightgnn.movies WHERE movie_id = %s", (movie_id,)).fetchone() is None:
        raise HTTPException(404, "Movie not found")


def read_preference(conn: Database, movie_id: int, session: CurrentSession) -> Preference:
    row = conn.execute(
        sql.SQL("SELECT {} FROM lightgnn.app_movie_preferences WHERE {} AND movie_id = %s")
        .format(sql.SQL(PREFERENCE_FIELDS), ACTOR_FILTER),
        (session.user.app_user_id, session.persona_id, movie_id),
    ).fetchone()
    return Preference.model_validate(row) if row is not None else Preference(movie_id=movie_id)


@history_router.get("/movies/{movie_id}/preference")
def get_preference(movie_id: MovieId, conn: Database, session: CurrentSession) -> PreferenceDetail:
    require_movie(conn, movie_id)
    preference = read_preference(conn, movie_id, session)
    baseline = None
    if session.persona_id is not None:
        baseline = conn.execute(
            """
            SELECT r.rating FROM lightgnn.app_users p
            JOIN lightgnn.ratings r ON r.user_id = p.bound_ml_user_id
            WHERE p.app_user_id = %s AND r.movie_id = %s
            """,
            (session.persona_id, movie_id),
        ).fetchone()
    return PreferenceDetail(**preference.model_dump(), baseline_rating=baseline["rating"] if baseline else None)


@history_router.put("/movies/{movie_id}/preference")
def put_preference(
    movie_id: MovieId, body: PreferenceWrite, conn: Database, session: CurrentSession
) -> Preference:
    require_movie(conn, movie_id)
    context = (session.user.app_user_id, session.persona_id, movie_id)
    if not any((body.rating, body.is_favorite, body.is_disliked, body.watched, body.is_hidden)):
        conn.execute(
            sql.SQL("DELETE FROM lightgnn.app_movie_preferences WHERE {} AND movie_id = %s").format(ACTOR_FILTER),
            context,
        )
        return Preference(movie_id=movie_id)

    row = conn.execute(
        f"""
        INSERT INTO lightgnn.app_movie_preferences AS p (
            app_user_id, persona_app_user_id, movie_id, rating, is_favorite, is_disliked, watched_at, is_hidden
        ) VALUES (%s, %s, %s, %s, %s, %s, CASE WHEN %s THEN now() END, %s)
        ON CONFLICT ON CONSTRAINT app_movie_preferences_context_key DO UPDATE
        SET rating = EXCLUDED.rating, is_favorite = EXCLUDED.is_favorite,
            is_disliked = EXCLUDED.is_disliked, is_hidden = EXCLUDED.is_hidden,
            watched_at = CASE WHEN EXCLUDED.watched_at IS NOT NULL THEN coalesce(p.watched_at, now()) END,
            updated_at = now()
        WHERE (p.rating, p.is_favorite, p.is_disliked, p.is_hidden, p.watched_at IS NOT NULL)
              IS DISTINCT FROM
              (EXCLUDED.rating, EXCLUDED.is_favorite, EXCLUDED.is_disliked,
               EXCLUDED.is_hidden, EXCLUDED.watched_at IS NOT NULL)
        RETURNING {PREFERENCE_FIELDS}
        """,
        (*context, body.rating, body.is_favorite, body.is_disliked, body.watched, body.is_hidden),
    ).fetchone()
    return Preference.model_validate(row) if row is not None else read_preference(conn, movie_id, session)


@history_router.get("/history/interactions")
def interaction_history(
    conn: Database, session: CurrentSession, page: PageNumber = 1, page_size: PageSize = 20
) -> Page[InteractionHistoryItem]:
    source, params = visible_history(session.user.app_user_id, session.persona_id)

    total = conn.execute(
        sql.SQL("SELECT count(*) AS total FROM ({}) AS history").format(source), params
    ).fetchone()["total"]
    rows = conn.execute(
        sql.SQL("""
            WITH page AS (
                SELECT * FROM ({}) AS history
                ORDER BY activity_at DESC, movie_id DESC LIMIT %s OFFSET %s
            )
            SELECT p.rating, p.activity_at, p.watched_at, p.is_favorite, p.is_disliked, m.*
            FROM page AS p JOIN lightgnn.movie_display AS m USING (movie_id)
            ORDER BY p.activity_at DESC, p.movie_id DESC
        """).format(source),
        (*params, page_size, (page - 1) * page_size),
    ).fetchall()
    items = [InteractionHistoryItem(movie=MovieSummary.model_validate(row), **row) for row in rows]
    return Page[InteractionHistoryItem](items=items, page=page, page_size=page_size, total=total)


@dataset_router.get("/users/ratings")
def dataset_ratings(
    conn: Database,
    user_id: DatasetUserId = None,
    user_idx: DatasetUserIndex = None,
    split: Split | None = None,
    page: PageNumber = 1,
    page_size: PageSize = 20,
) -> DatasetHistory:
    if (user_id is None) == (user_idx is None):
        raise HTTPException(422, "Provide exactly one of user_id or user_idx")
    user = find_dataset_user(conn, user_id=user_id, user_idx=user_idx)
    if user is None:
        raise HTTPException(404, "MovieLens user not found")

    source = sql.SQL("FROM lightgnn.ratings WHERE user_id = %s")
    params = (user["user_id"],)
    if split == "unassigned":
        source += sql.SQL(" AND model_split IS NULL")
    elif split is not None:
        source += sql.SQL(" AND model_split = %s")
        params += (split,)

    total = conn.execute(sql.SQL("SELECT count(*) AS total ") + source, params).fetchone()["total"]
    rows = conn.execute(
        sql.SQL("""
            WITH page AS (
                SELECT movie_id, rating, rated_at, model_split {}
                ORDER BY rated_at DESC, movie_id DESC LIMIT %s OFFSET %s
            )
            SELECT p.rating, p.rated_at, p.model_split, m.*
            FROM page AS p JOIN lightgnn.movie_display AS m USING (movie_id)
            ORDER BY p.rated_at DESC, p.movie_id DESC
        """).format(source),
        (*params, page_size, (page - 1) * page_size),
    ).fetchall()
    items = [DatasetRating(movie=MovieSummary.model_validate(row), **row) for row in rows]
    return DatasetHistory(items=items, page=page, page_size=page_size, total=total, **user)
