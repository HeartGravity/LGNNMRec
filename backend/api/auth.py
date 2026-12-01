from hashlib import sha256
from secrets import token_urlsafe

from argon2.exceptions import InvalidHashError, VerificationError
from fastapi import APIRouter, HTTPException, Request, Response

from ..core.authentication import PROFILE_COLUMNS, CurrentSession, authentication_required, password_hasher
from ..core.database import Database
from ..schemas.accounts import Context, Guest, Login, Me, Onboarding, Persona, PersonaPreview, Profile, Register, SessionResponse


auth_router = APIRouter(prefix="/auth", tags=["accounts"])
me_router = APIRouter(prefix="/me", tags=["current session"])
persona_router = APIRouter(prefix="/personas", tags=["personas"])
PERSONAS = """
    SELECT p.app_user_id, p.display_name, p.persona_tag, p.persona_desc,
           u.user_id AS movielens_user_id, u.user_idx
    FROM lightgnn.app_users AS p
    JOIN lightgnn.movielens_users AS u ON u.user_id = p.bound_ml_user_id
    WHERE p.account_type = 'dataset_persona' AND u.user_idx IS NOT NULL
"""


def issue_session(conn: Database, user: dict, hours: int) -> SessionResponse:
    token = token_urlsafe(32)
    user_id = user["app_user_id"]
    conn.execute(
        "DELETE FROM lightgnn.app_sessions WHERE app_user_id = %s AND expires_at <= now()",
        (user_id,),
    )
    session = conn.execute(
        """
        INSERT INTO lightgnn.app_sessions (token_digest, app_user_id, expires_at)
        VALUES (%s, %s, now() + make_interval(hours => %s))
        RETURNING expires_at
        """,
        (sha256(token.encode("ascii")).digest(), user_id, hours),
    ).fetchone()
    return SessionResponse(user=Profile.model_validate(user), access_token=token, **session)


@auth_router.post("/register", status_code=201)
def register(body: Register, request: Request, conn: Database) -> SessionResponse:
    hashed = password_hasher.hash(body.password.get_secret_value())
    user = conn.execute(
        f"""
        INSERT INTO lightgnn.app_users (display_name, email, password_hash)
        VALUES (%s, %s, %s)
        ON CONFLICT (lower(email)) WHERE email IS NOT NULL DO NOTHING
        RETURNING {PROFILE_COLUMNS}
        """,
        (body.display_name, body.email, hashed),
    ).fetchone()
    if user is None:
        raise HTTPException(409, "Email is already registered")
    return issue_session(conn, user, request.app.state.session_hours)


@auth_router.post("/login")
def login(body: Login, request: Request, conn: Database) -> SessionResponse:
    user = conn.execute(
        f"""
        SELECT {PROFILE_COLUMNS}, password_hash
        FROM lightgnn.app_users
        WHERE lower(email) = lower(%s) AND account_type = 'registered'
        """,
        (body.email,),
    ).fetchone()
    hashed = user["password_hash"] if user else request.app.state.dummy_password_hash
    password = body.password.get_secret_value()
    try:
        password_hasher.verify(hashed, password)
    except (VerificationError, InvalidHashError):
        raise authentication_required("Invalid email or password") from None
    if user is None:
        raise authentication_required("Invalid email or password")
    if password_hasher.check_needs_rehash(hashed):
        conn.execute(
            "UPDATE lightgnn.app_users SET password_hash = %s WHERE app_user_id = %s AND password_hash = %s",
            (password_hasher.hash(password), user["app_user_id"], hashed),
        )
    return issue_session(conn, user, request.app.state.session_hours)


@auth_router.post("/guest", status_code=201)
def guest(request: Request, conn: Database, body: Guest | None = None) -> SessionResponse:
    user = conn.execute(
        f"""
        INSERT INTO lightgnn.app_users (account_type, display_name)
        VALUES ('guest', %s)
        RETURNING {PROFILE_COLUMNS}
        """,
        ((body or Guest()).display_name,),
    ).fetchone()
    return issue_session(conn, user, request.app.state.session_hours)


@auth_router.post("/logout", status_code=204)
def logout(conn: Database, session: CurrentSession) -> Response:
    conn.execute("DELETE FROM lightgnn.app_sessions WHERE token_digest = %s", (session.token_digest,))
    return Response(status_code=204)


def load_persona(conn: Database, persona_id: int | None) -> Persona | None:
    if persona_id is None:
        return None
    row = conn.execute(PERSONAS + " AND p.app_user_id = %s", (persona_id,)).fetchone()
    return Persona.model_validate(row) if row is not None else None


@persona_router.get("")
def list_personas(conn: Database) -> list[PersonaPreview]:
    rows = conn.execute(
        f"""
        WITH presets AS ({PERSONAS})
        SELECT p.*, to_jsonb(history) AS history_summary
        FROM presets AS p
        CROSS JOIN LATERAL (
            SELECT count(*) AS rating_count, avg(rating)::float8 AS avg_rating,
                   min(rated_at) AS first_rated_at, max(rated_at) AS last_rated_at
            FROM lightgnn.ratings WHERE user_id = p.movielens_user_id
        ) AS history
        ORDER BY p.app_user_id
        """
    ).fetchall()
    return [PersonaPreview.model_validate(row) for row in rows]


@me_router.get("")
def me(conn: Database, session: CurrentSession) -> Me:
    return Me(user=session.user, persona=load_persona(conn, session.persona_id))


@me_router.put("/context")
def set_context(body: Context, conn: Database, session: CurrentSession) -> Me:
    persona = load_persona(conn, body.persona_app_user_id)
    if body.persona_app_user_id is not None and persona is None:
        raise HTTPException(404, "Persona not found")
    updated = conn.execute(
        """
        UPDATE lightgnn.app_sessions SET persona_app_user_id = %s
        WHERE token_digest = %s AND expires_at > now()
        """,
        (body.persona_app_user_id, session.token_digest),
    )
    if updated.rowcount == 0:
        raise authentication_required()
    return Me(user=session.user, persona=persona)


@me_router.put("/onboarding")
def onboard(body: Onboarding, conn: Database, session: CurrentSession) -> Me:
    genres = list(dict.fromkeys(body.preferred_genres))
    if genres:
        valid_genres = conn.execute(
            "SELECT DISTINCT unnest(genres) AS genre FROM lightgnn.movies WHERE genres && %s::text[]",
            (genres,),
        ).fetchall()
        if not set(genres) <= {row["genre"] for row in valid_genres}:
            raise HTTPException(422, "Use a genre from GET /api/v1/movies/genres")
    favorites = list(dict.fromkeys(body.favorite_movie_ids))
    if favorites:
        if session.persona_id is not None:
            raise HTTPException(409, "Choose favorite films in your personal context")
        eligible = conn.execute(
            "SELECT count(*) AS count FROM lightgnn.movies WHERE movie_id = ANY(%s) AND item_idx IS NOT NULL",
            (favorites,),
        ).fetchone()["count"]
        if eligible != len(favorites):
            raise HTTPException(422, "Favorite films must be in the model catalog")
        conn.execute(
            """
            INSERT INTO lightgnn.app_movie_preferences AS p (app_user_id, movie_id, is_favorite)
            SELECT %s, movie_id, true FROM unnest(%s::integer[]) AS movie_id ORDER BY movie_id
            ON CONFLICT ON CONSTRAINT app_movie_preferences_context_key DO UPDATE
            SET is_favorite = true, is_disliked = false, updated_at = now()
            WHERE NOT p.is_favorite OR p.is_disliked
            """,
            (session.user.app_user_id, favorites),
        )
    user = conn.execute(
        f"""
        UPDATE lightgnn.app_users SET preferred_genres = %s, onboarding_completed = true
        WHERE app_user_id = %s
        RETURNING {PROFILE_COLUMNS}
        """,
        (genres, session.user.app_user_id),
    ).fetchone()
    if user is None:
        raise authentication_required()
    return Me(user=Profile.model_validate(user), persona=load_persona(conn, session.persona_id))
