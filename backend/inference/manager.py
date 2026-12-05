from collections import OrderedDict
from pathlib import Path
from threading import Lock
from typing import Literal

from .engine import ModelSpec, PreparedModel, load_model


class ModelManager:
    def __init__(self, root: Path, catalog_shape: tuple[int, int], capacity: int = 2):
        self.root = root.resolve()
        self.catalog_shape = catalog_shape
        self.capacity = capacity
        self._cache: OrderedDict[str, PreparedModel] = OrderedDict()
        self._cache_lock = Lock()
        self._load_lock = Lock()

    def cached(self, spec: ModelSpec, *, touch: bool = False) -> PreparedModel | None:
        with self._cache_lock:
            model = self._cache.get(spec.key)
            if model is None or model.spec != spec:
                return None
            if touch:
                self._cache.move_to_end(spec.key)
            return model

    def get(self, spec: ModelSpec) -> PreparedModel:
        return self.get_with_state(spec)[0]

    def get_with_state(self, spec: ModelSpec) -> tuple[PreparedModel, Literal['warm', 'waited', 'loaded']]:
        model = self.cached(spec, touch=True)
        if model is not None:
            return model, 'warm'
        # Serialize cold loads while allowing requests with warm models to proceed.
        with self._load_lock:
            model = self.cached(spec, touch=True)
            if model is not None:
                return model, 'waited'
            model = load_model(spec, self.root, self.catalog_shape)
            with self._cache_lock:
                self._cache[spec.key] = model
                self._cache.move_to_end(spec.key)
                if len(self._cache) > self.capacity:
                    self._cache.popitem(last=False)
            return model, 'loaded'
