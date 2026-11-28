import numpy as np
from scipy.sparse import csr_matrix


def unpack_compact_csr_to_dense(
    shape: tuple[int, int],
    indptr: np.ndarray,
    indices: np.ndarray,
    data: np.ndarray,
    out_dtype=np.float32,
) -> np.ndarray:
    n_rows, n_cols = map(int, shape)
    result = np.zeros((n_rows, n_cols), dtype=out_dtype)
    rows = np.repeat(np.arange(n_rows, dtype=np.int32), np.diff(indptr))
    result[rows, indices] = data
    return result


def propagate_embeddings(
    embeddings: np.ndarray,
    adjacency: csr_matrix,
    n_layers: int,
    *,
    residual: bool,
    aggregation: str,
    item_start: int | None = None,
) -> tuple[np.ndarray, tuple[np.ndarray, ...]]:
    current = embeddings
    combined = current.copy()
    item_layers = []
    for _ in range(n_layers):
        if item_start is not None:
            item_layers.append(current[item_start:].copy())
        next_layer = adjacency.dot(current)
        if residual:
            next_layer += current
        current = next_layer
        combined += current
    if aggregation == "mean":
        combined /= n_layers + 1
    return combined, tuple(item_layers)


def sparse_propagate_scipy(
    u_emb: np.ndarray,
    i_emb: np.ndarray,
    adj_csr: csr_matrix,
    n_layers: int,
    residual: bool = False,
    agg: str = "sum",
    bipartite_half: bool = False,
) -> tuple[np.ndarray, np.ndarray]:
    """Entry point used by the existing export and benchmark scripts."""
    embeddings = np.vstack([u_emb, i_emb]).astype(np.float32, copy=False)
    combined, _ = propagate_embeddings(
        embeddings, adj_csr, n_layers, residual=residual, aggregation=agg
    )
    return combined[:u_emb.shape[0]], combined[u_emb.shape[0]:]
