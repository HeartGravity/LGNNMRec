from pathlib import Path

import numpy as np

from .engine import ModelSpec, ModelUnavailable, csr_parts, verified_model_pack


def edge_weight(parts: tuple[np.ndarray, ...], row: int, col: int) -> float:
    pointers, indices, values = parts
    span = slice(pointers[row], pointers[row + 1])
    return float(values[span][indices[span] == col].sum(dtype=np.float32))


def inspect_model(
    spec: ModelSpec,
    root: Path,
    user_idx: int,
    training_indices: list[int],
    recommendation_indices: list[int],
    *, include_embeddings: bool = True,
) -> tuple[dict[int, tuple[float, float]], dict[int, list[float]]]:
    if not 0 <= user_idx < spec.n_users or any(
        not 0 <= item < spec.n_items for item in (*training_indices, *recommendation_indices)
    ):
        raise ModelUnavailable("MovieLens indices are outside the model range")

    nodes = spec.n_users + spec.n_items
    with verified_model_pack(spec, root) as pack:
        adjacency = csr_parts(pack, "adj", (nodes, nodes))
        weights = {
            item: (
                edge_weight(adjacency, user_idx, spec.n_users + item),
                edge_weight(adjacency, spec.n_users + item, user_idx),
            )
            for item in training_indices
        }
        if not include_embeddings:
            return weights, {}
        del adjacency
        pointers, indices, values = csr_parts(pack, "emb", (nodes, spec.dim))
        embeddings = {}
        for index in (user_idx, *(spec.n_users + item for item in recommendation_indices)):
            span = slice(pointers[index], pointers[index + 1])
            vector = np.zeros(spec.dim, dtype=np.float32)
            vector[indices[span]] = values[span]
            embeddings[index] = vector.tolist()
    return weights, embeddings
