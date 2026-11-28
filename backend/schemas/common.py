from typing import Annotated

from fastapi import Query
from pydantic import BaseModel, ConfigDict


PageNumber = Annotated[int, Query(ge=1, le=1_000_000)]
PageSize = Annotated[int, Query(ge=1, le=100)]
DatasetUserId = Annotated[int | None, Query(ge=1, le=2_147_483_647)]
DatasetUserIndex = Annotated[int | None, Query(ge=0, le=2_147_483_647)]


class InputModel(BaseModel):
    model_config = ConfigDict(extra="forbid")


class Page[T](BaseModel):
    items: list[T]
    page: int
    page_size: int
    total: int
