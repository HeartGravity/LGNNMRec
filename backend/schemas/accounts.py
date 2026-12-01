from datetime import datetime
from typing import Annotated, Literal

from pydantic import BaseModel, EmailStr, Field, SecretStr, StringConstraints

from .common import InputModel
from .movies import Genre


DisplayName = Annotated[
    str, StringConstraints(strip_whitespace=True, min_length=1, max_length=80, pattern=r"^[^\x00]+$")
]


class Register(InputModel):
    email: EmailStr
    display_name: DisplayName
    password: Annotated[SecretStr, Field(min_length=8, max_length=128)]


class Login(InputModel):
    email: EmailStr
    password: Annotated[SecretStr, Field(min_length=1, max_length=128)]


class Guest(InputModel):
    display_name: DisplayName = "访客"


class Profile(BaseModel):
    app_user_id: int
    account_type: Literal["registered", "guest"]
    display_name: str
    email: str | None
    preferred_genres: list[str]
    onboarding_completed: bool


class Persona(BaseModel):
    app_user_id: int
    display_name: str
    persona_tag: str | None
    persona_desc: str | None
    movielens_user_id: int
    user_idx: int


class PersonaHistorySummary(BaseModel):
    rating_count: int
    avg_rating: float | None
    first_rated_at: datetime | None
    last_rated_at: datetime | None


class PersonaPreview(Persona):
    history_summary: PersonaHistorySummary


class Context(InputModel):
    persona_app_user_id: Annotated[int, Field(gt=0, le=9_223_372_036_854_775_807)] | None


class Onboarding(InputModel):
    preferred_genres: list[Genre] = Field(max_length=32)
    favorite_movie_ids: list[Annotated[int, Field(gt=0, le=2_147_483_647)]] = Field(default_factory=list, max_length=12)


class Me(BaseModel):
    user: Profile
    persona: Persona | None = None


class SessionResponse(Me):
    access_token: str
    token_type: Literal["bearer"] = "bearer"
    expires_at: datetime
