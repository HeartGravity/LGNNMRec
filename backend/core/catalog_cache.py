import json
import logging
from collections.abc import Callable
from hashlib import sha256
from time import monotonic
from typing import Annotated, TypeVar

from fastapi import Depends, Request
from pydantic import TypeAdapter, ValidationError
from redis import Redis
from redis.backoff import NoBackoff
from redis.exceptions import RedisError
from redis.retry import Retry

from db.import_common import connection_options


T = TypeVar("T")
logger = logging.getLogger(__name__)


class CatalogCache:
    """Cache public catalog data while keeping PostgreSQL available on a cache miss or Redis outage."""

    def __init__(self, client: Redis | None, namespace: str):
        self.client = client
        self.namespace = namespace
        self.retry_at = 0.0

    def get_or_load(self, name: str, params: object, ttl: int, schema: TypeAdapter[T], load: Callable[[], T]) -> T:
        client = self.client
        if client is None or monotonic() < self.retry_at:
            return load()

        serialized = json.dumps(params, sort_keys=True, separators=(",", ":"), ensure_ascii=False)
        key = f"{self.namespace}:{name}:{sha256(serialized.encode()).hexdigest()}"
        try:
            cached = client.get(key)
        except RedisError:
            self._back_off()
            return load()
        if cached is not None:
            try:
                return schema.validate_json(cached)
            except ValidationError:
                pass

        value = load()
        try:
            client.set(key, schema.dump_json(value), ex=ttl)
        except RedisError:
            self._back_off()
        return value

    def _back_off(self):
        now = monotonic()
        if now >= self.retry_at:
            logger.warning("Redis catalog cache unavailable. Falling back to PostgreSQL for 10 seconds.")
            self.retry_at = now + 10

    def close(self):
        if self.client is not None:
            self.client.close()


def create_catalog_cache(config: dict[str, str]) -> CatalogCache:
    url = config.get("LIGHTGNN_REDIS_URL", "redis://127.0.0.1:6379/0").strip()
    database = connection_options(config)
    target = json.dumps([database[name] for name in ("host", "port", "dbname")])
    namespace = f"lightgnn:catalog:v1:{sha256(target.encode()).hexdigest()[:12]}"
    client = None
    if url:
        try:
            client = Redis.from_url(url, socket_connect_timeout=.2, socket_timeout=.2, retry=Retry(NoBackoff(), 0))
        except (ValueError, RedisError):
            logger.warning("Invalid Redis catalog cache configuration. Using PostgreSQL directly.")
    return CatalogCache(client, namespace)


def get_catalog_cache(request: Request) -> CatalogCache:
    return request.app.state.catalog_cache


PublicCatalogCache = Annotated[CatalogCache, Depends(get_catalog_cache)]
