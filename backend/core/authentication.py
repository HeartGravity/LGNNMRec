import re
from dataclasses import dataclass
from hashlib import sha256
from typing import Annotated

from argon2 import PasswordHasher
from fastapi import Depends, HTTPException
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from psycopg import Connection

from ..schemas.accounts import Profile
from .database import Database, DatabasePool


bearer = HTTPBearer(auto_error=False)
password_hasher = PasswordHasher()
token_pattern = re.compile(r"[A-Za-z0-9_-]{43}")
PROFILE_COLUMNS = "app_user_id, account_type, display_name, email, preferred_genres, onboarding_completed"
BearerCredentials = Annotated[HTTPAuthorizationCredentials | None, Depends(bearer)]


@dataclass(frozen=True)
class Session:
    token_digest: bytes
    user: Profile
    persona_id: int | None


def authentication_required(detail: str = "A valid bearer token is required") -> HTTPException:
    return HTTPException(401, detail, headers={"WWW-Authenticate": "Bearer"})


def resolve_session(conn: Connection, credentials: HTTPAuthorizationCredentials | None) -> Session:
    if credentials is None or not token_pattern.fullmatch(credentials.credentials):
        raise authentication_required()
    token_digest = sha256(credentials.credentials.encode("ascii")).digest()
    row = conn.execute(
        f"""
        SELECT {PROFILE_COLUMNS}, s.persona_app_user_id
        FROM lightgnn.app_sessions AS s
        JOIN lightgnn.app_users AS u USING (app_user_id)
        WHERE s.token_digest = %s AND s.expires_at > now()
          AND u.account_type IN ('registered', 'guest')
        """,
        (token_digest,),
    ).fetchone()
    if row is None:
        raise authentication_required()
    return Session(token_digest, Profile.model_validate(row), row["persona_app_user_id"])


def get_session(conn: Database, credentials: BearerCredentials) -> Session:
    return resolve_session(conn, credentials)


def get_session_with_pool(pool: DatabasePool, credentials: BearerCredentials) -> Session:
    with pool.connection() as conn:
        return resolve_session(conn, credentials)


CurrentSession = Annotated[Session, Depends(get_session, scope="function")]
