from math import log2

import numpy as np


CUTOFFS = (20, 40)
DISCOUNTS = tuple(1 / log2(rank + 1) for rank in range(1, max(CUTOFFS) + 1))
PROTOCOL = "movielens_fp16_v1"
SPLITS = {
    "valid": {"split": "valid", "source_file": "valMat.pkl", "purpose": "retrospective_holdout"},
    "test": {"split": "test", "source_file": "tstMat.pkl", "purpose": "checkpoint_selection"},
}


def ranking_metrics(ranked: list[int], relevant: set[int]) -> list[dict]:
    hit_ranks = [rank for rank, item in enumerate(ranked[:max(CUTOFFS)], start=1) if item in relevant]
    results = []
    for k in CUTOFFS:
        hits = [rank for rank in hit_ranks if rank <= k]
        ideal = sum(DISCOUNTS[:min(k, len(relevant))])
        results.append({
            "k": k,
            "hits": len(hits),
            "recall": len(hits) / len(relevant) if relevant else None,
            "ndcg": sum(DISCOUNTS[rank - 1] for rank in hits) / ideal if ideal else None,
        })
    return results


def batch_top_indices(scores: np.ndarray, k: int) -> np.ndarray:
    """Rank a score matrix by descending score, then ascending item index."""
    k = min(k, scores.shape[1])
    positions = np.argpartition(scores, -k, axis=1)[:, -k:].copy()
    values = np.take_along_axis(scores, positions, axis=1)
    cutoff = values.min(axis=1)
    tied = scores == cutoff[:, None]
    for i in np.flatnonzero(tied.sum(axis=1) > (values == cutoff[:, None]).sum(axis=1)):
        above = np.flatnonzero(scores[i] > cutoff[i])
        at_cutoff = np.flatnonzero(tied[i])[: k - len(above)]
        positions[i] = np.concatenate((above, at_cutoff))
    values = np.take_along_axis(scores, positions, axis=1)
    order = np.lexsort((positions, -values), axis=1)
    return np.take_along_axis(positions, order, axis=1)
