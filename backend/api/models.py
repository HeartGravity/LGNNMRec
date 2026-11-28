from fastapi import APIRouter, HTTPException

from ..core.database import DatabasePool
from ..inference.engine import ModelSpec
from ..repositories.models import find_model, list_models
from ..schemas.recommendations import ModelKey, ModelSummary
from .model_dependencies import Models, model_summary, require_online_model


router = APIRouter(prefix="/models", tags=["models"])


@router.get("")
def model_catalog(pool: DatabasePool, manager: Models) -> list[ModelSummary]:
    with pool.connection() as conn:
        rows = list_models(conn)
    return [model_summary(row, manager) for row in rows]


@router.get("/{model_key}")
def model_details(model_key: ModelKey, pool: DatabasePool, manager: Models) -> ModelSummary:
    with pool.connection() as conn:
        row = find_model(conn, model_key)
    if row is None:
        raise HTTPException(404, "Recommendation model not found")
    return model_summary(row, manager)


@router.post("/{model_key}/load")
def warm_model(model_key: ModelKey, pool: DatabasePool, manager: Models) -> ModelSummary:
    with pool.connection() as conn:
        row = require_online_model(find_model(conn, model_key), model_key)
    model = manager.get(ModelSpec.from_registry(row))
    return model_summary(row, manager, model)
