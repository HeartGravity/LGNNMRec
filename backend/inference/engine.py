import hashlib
import os
from contextlib import contextmanager
from dataclasses import dataclass
from pathlib import Path
from time import perf_counter
from typing import Callable
from zipfile import BadZipFile

import numpy as np
from scipy.sparse import csr_matrix

from .sparse import propagate_embeddings, unpack_compact_csr_to_dense


class ModelUnavailable(RuntimeError):
    pass


@dataclass(frozen=True)
class ModelSpec:
    key: str
    path: str
    sha256: str
    size: int
    n_users: int
    n_items: int
    dim: int
    layers: int
    residual: bool
    aggregation: str

    @classmethod
    def from_registry(cls, row: dict) -> "ModelSpec":
        key = row["model_key"]
        try:
            metadata = row["metrics_json"]
            artifact = metadata["artifacts"]["fp16"]
            spec = cls(
                key, row["artifact_relpath"], artifact["sha256"], int(artifact["bytes"]),
                int(metadata["n_users"]), int(metadata["n_items"]), int(metadata["dim"]),
                row["gnn_layer"], metadata["residual"], metadata["aggregation"],
            )
            if not isinstance(spec.path, str) or spec.path != artifact["path"]:
                raise ValueError("registered artifact paths disagree")
            if min(spec.size, spec.n_users, spec.n_items, spec.dim, spec.layers) < 1:
                raise ValueError("non-positive artifact dimensions")
            if not isinstance(spec.residual, bool) or spec.aggregation not in ("sum", "mean"):
                raise ValueError("unsupported propagation settings")
            return spec
        except (KeyError, TypeError, ValueError, OverflowError) as exc:
            raise ModelUnavailable(f"Invalid registry metadata for {key}: {exc}") from exc


@dataclass(frozen=True)
class PreparedModel:
    spec: ModelSpec
    embeddings: np.ndarray
    item_layers: tuple[np.ndarray, ...]
    artifact_load_ms: float
    propagation_ms: float

    def recommend_user(self, user_idx: int, excluded: set[int], limit: int) -> list[tuple[int, float]]:
        if not 0 <= user_idx < self.spec.n_users:
            raise ModelUnavailable("MovieLens user_idx is outside the model range")
        return self.rank(self.embeddings[user_idx], excluded, limit)

    def recommend_new_user(
        self, seeds: list[int], excluded: set[int], limit: int,
        *, on_layer: Callable[[int, float, float], None] | None = None,
    ) -> list[tuple[int, float]] | None:
        indices = self.item_indices(seeds)
        if not indices.size:
            return None
        current = np.zeros(self.spec.dim, dtype=np.float32)
        combined = current.copy()
        for depth, layer in enumerate(self.item_layers, 1):
            started = perf_counter() if on_layer else 0.0
            neighbors = layer[indices].mean(axis=0)
            if self.spec.residual:
                neighbors += current
            current = neighbors
            combined += current
            if on_layer:
                on_layer(depth, (perf_counter() - started) * 1000, float(np.linalg.norm(current)))
        if self.spec.aggregation == "mean":
            combined /= self.spec.layers + 1
        if not combined.any():
            return None
        return self.rank(combined, excluded, limit)

    def item_indices(self, indices) -> np.ndarray:
        values = np.fromiter(indices, dtype=np.intp)
        if values.size and (values.min() < 0 or values.max() >= self.spec.n_items):
            raise ModelUnavailable("MovieLens item_idx is outside the model range")
        return values

    def rank(self, vector: np.ndarray, excluded: set[int], limit: int) -> list[tuple[int, float]]:
        scores = np.einsum("ij,j->i", self.embeddings[self.spec.n_users:], vector)
        scores[self.item_indices(excluded)] = -np.inf
        return self.top_scores(scores, limit)

    def similar_items(self, item_idx: int, limit: int) -> list[tuple[int, float]]:
        self.item_indices([item_idx])
        items = self.embeddings[self.spec.n_users:]
        norms = np.sqrt(np.einsum("ij,ij->i", items, items, dtype=np.float64))
        if norms[item_idx] == 0:
            return []
        products = np.einsum("ij,j->i", items, items[item_idx], dtype=np.float64)
        scores = np.full(items.shape[0], -np.inf)
        np.divide(products, norms * norms[item_idx], out=scores, where=norms > 0)
        np.clip(scores, -1, 1, out=scores, where=norms > 0)
        scores[item_idx] = -np.inf
        return self.top_scores(scores, limit)

    def item_cosines(self, candidates: list[int], seeds: list[int]) -> np.ndarray:
        items = self.embeddings[self.spec.n_users:]
        left = items[self.item_indices(candidates)]
        right = items[self.item_indices(seeds)]
        norms = np.linalg.norm(left, axis=1)[:, None] * np.linalg.norm(right, axis=1)
        products = np.einsum("id,jd->ij", left, right)
        cosines = np.zeros_like(products)
        np.divide(products, norms, out=cosines, where=norms > 0)
        return np.clip(cosines, -1, 1)

    @staticmethod
    def top_scores(scores: np.ndarray, limit: int) -> list[tuple[int, float]]:
        # Stable sorting uses the ascending item_idx as the tie-breaker.
        top = np.argsort(-scores, kind="stable")[:limit]
        return [(int(index), float(scores[index])) for index in top if np.isfinite(scores[index])]


def csr_parts(pack, name: str, shape: tuple[int, int]) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    if not np.array_equal(pack[f"{name}_shape"], shape):
        raise ValueError(f"unexpected {name} shape")
    pointers, indices, values = (pack[f"{name}_{field}"] for field in ("indptr", "indices", "data"))
    if (
        pointers.shape != (shape[0] + 1,)
        or pointers.dtype.kind not in "iu"
        or indices.ndim != 1
        or indices.dtype.kind not in "iu"
        or values.shape != indices.shape
        or values.dtype != np.float16
        or pointers[0] != 0
        or pointers[-1] != values.size
        or (pointers[1:] < pointers[:-1]).any()
        or (indices.size and (indices.min() < 0 or indices.max() >= shape[1]))
        or not np.isfinite(values).all()
    ):
        raise ValueError(f"invalid {name} CSR arrays")
    return pointers, indices, values


@contextmanager
def verified_model_pack(spec: ModelSpec, root: Path):
    try:
        relative = Path(spec.path)
        path = (root / relative).resolve()
        if relative.is_absolute() or not path.is_relative_to(root) or path.suffix.lower() != ".npz":
            raise ValueError("artifact path must be an NPZ under the model directory")
        with path.open("rb") as artifact:
            if os.fstat(artifact.fileno()).st_size != spec.size:
                raise ValueError("artifact size differs from the registry")
            if hashlib.file_digest(artifact, "sha256").hexdigest() != spec.sha256:
                raise ValueError("artifact SHA-256 differs from the registry")
            artifact.seek(0)
            with np.load(artifact, allow_pickle=False) as pack:
                expected = {
                    "n_users": spec.n_users, "n_items": spec.n_items, "dim": spec.dim,
                    "gnn_layer": spec.layers, "residual": spec.residual, "bipartite_half": False,
                }
                for name, value in expected.items():
                    if not np.array_equal(pack[name], value):
                        raise ValueError(f"unexpected {name}")
                yield pack
    except (OSError, ValueError, TypeError, KeyError, EOFError, BadZipFile, OverflowError) as exc:
        raise ModelUnavailable(f"Cannot read model {spec.key}: {exc}") from exc


def load_model(spec: ModelSpec, root: Path, catalog_shape: tuple[int, int]) -> PreparedModel:
    started = perf_counter()
    try:
        if (spec.n_users, spec.n_items) != catalog_shape:
            raise ValueError("registry dimensions disagree with the MovieLens database mappings")
        with verified_model_pack(spec, root) as pack:
            nodes = spec.n_users + spec.n_items
            emb_shape = (nodes, spec.dim)
            adj_shape = (nodes, nodes)
            embeddings = unpack_compact_csr_to_dense(emb_shape, *csr_parts(pack, "emb", emb_shape))
            pointers, indices, values = csr_parts(pack, "adj", adj_shape)
            adjacency = csr_matrix((values.astype(np.float32), indices, pointers), shape=adj_shape)
        loaded = perf_counter()
        combined, item_layers = propagate_embeddings(
            embeddings, adjacency, spec.layers, residual=spec.residual,
            aggregation=spec.aggregation, item_start=spec.n_users,
        )
        if not np.isfinite(combined).all():
            raise ValueError("propagation produced non-finite embeddings")
        for matrix in (combined, *item_layers):
            matrix.flags.writeable = False
        return PreparedModel(spec, combined, item_layers, (loaded - started) * 1000, (perf_counter() - loaded) * 1000)
    except (ValueError, TypeError, OverflowError) as exc:
        raise ModelUnavailable(f"Cannot load model {spec.key}: {exc}") from exc
