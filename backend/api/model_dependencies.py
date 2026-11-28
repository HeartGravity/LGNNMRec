from typing import Annotated

from fastapi import Depends, HTTPException, Request

from ..inference.engine import ModelSpec, ModelUnavailable, PreparedModel
from ..inference.manager import ModelManager
from ..schemas.recommendations import ModelSummary


def get_manager(request: Request) -> ModelManager:
    return request.app.state.model_manager


Models = Annotated[ModelManager, Depends(get_manager)]


def require_online_model(row: dict | None, model_key: str | None) -> dict:
    if row is None:
        if model_key is None:
            raise HTTPException(503, "No default recommendation model is registered")
        raise HTTPException(404, "Recommendation model not found")
    if not row["is_online_enabled"]:
        if model_key is None:
            raise HTTPException(503, "The default recommendation model is offline")
        raise HTTPException(409, "This model is disabled for online inference")
    return row


def model_summary(row: dict, manager: ModelManager, prepared: PreparedModel | None = None) -> ModelSummary:
    if prepared is None and row["is_online_enabled"]:
        try:
            prepared = manager.cached(ModelSpec.from_registry(row))
        except ModelUnavailable:
            pass
    return ModelSummary(
        **row,
        is_loaded=prepared is not None,
        artifact_load_ms=prepared.artifact_load_ms if prepared else None,
        propagation_ms=prepared.propagation_ms if prepared else None,
    )
