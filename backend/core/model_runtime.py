import logging
from pathlib import Path

from psycopg_pool import ConnectionPool

from db.import_common import MODELS_DIR, ROOT

from ..inference.engine import ModelSpec, ModelUnavailable
from ..inference.manager import ModelManager
from ..repositories.models import find_model, model_catalog_shape


logger = logging.getLogger("uvicorn.error")


def prepare_models(pool: ConnectionPool, config: dict[str, str]) -> ModelManager:
    root = ROOT / Path(config.get("LIGHTGNN_MODEL_DIR") or MODELS_DIR)
    capacity = int(config.get("LIGHTGNN_MODEL_CACHE_SIZE", "2"))
    if not 1 <= capacity <= 6:
        raise ValueError("LIGHTGNN_MODEL_CACHE_SIZE must be between 1 and 6.")
    with pool.connection() as conn:
        try:
            catalog_shape = model_catalog_shape(conn)
        except ValueError as exc:
            logger.warning("Model mappings unavailable: %s", exc)
            catalog_shape = (0, 0)
        row = find_model(conn)
    manager = ModelManager(root, catalog_shape, capacity)
    if row is not None and row["is_online_enabled"]:
        try:
            model = manager.get(ModelSpec.from_registry(row))
            logger.info(
                "Prepared %s in %.1f ms (artifact %.1f ms, propagation %.1f ms)",
                model.spec.key, model.artifact_load_ms + model.propagation_ms,
                model.artifact_load_ms, model.propagation_ms,
            )
        except ModelUnavailable as exc:
            logger.warning("Default recommendation model unavailable: %s", exc)
    else:
        logger.warning("No enabled default recommendation model is registered.")
    return manager
