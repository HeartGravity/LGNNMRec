import json
import platform
import sys
from pathlib import Path
from time import perf_counter

import numpy as np
import psutil

from ..inference.engine import ModelSpec, PreparedModel, load_model
from .metrics import CUTOFFS, batch_top_indices, ranking_metrics


def peak_process_mib() -> float:
    memory = psutil.Process().memory_info()
    if hasattr(memory, "peak_wset"):
        return memory.peak_wset / 2**20
    from resource import RUSAGE_SELF, getrusage

    units_per_mib = 2**20 if platform.system() == "Darwin" else 1024
    return getrusage(RUSAGE_SELF).ru_maxrss / units_per_mib


def evaluate_quality(model: PreparedModel, cohort: dict, batch_size: int) -> list[dict]:
    users = cohort["users"]
    train_ptr, train = cohort["train_ptr"], cohort["train_items"]
    relevant_ptr, relevant = cohort["relevant_ptr"], cohort["relevant_items"]
    recall = np.zeros(len(CUTOFFS))
    ndcg = np.zeros(len(CUTOFFS))
    item_vectors = model.embeddings[model.spec.n_users:]
    for start in range(0, len(users), batch_size):
        end = min(start + batch_size, len(users))
        scores = model.embeddings[users[start:end]] @ item_vectors.T
        for i in range(start, end):
            scores[i - start, train[train_ptr[i]:train_ptr[i + 1]]] = -np.inf
        ranked = batch_top_indices(scores, max(CUTOFFS))
        for i in range(start, end):
            row = ranked[i - start]
            recommendations = row[np.isfinite(scores[i - start, row])].tolist()
            for j, metric in enumerate(ranking_metrics(
                recommendations, set(relevant[relevant_ptr[i]:relevant_ptr[i + 1]].tolist()),
            )):
                recall[j] += metric["recall"]
                ndcg[j] += metric["ndcg"]
    return [
        {"k": k, "recall": float(recall[i] / len(users)), "ndcg": float(ndcg[i] / len(users))}
        for i, k in enumerate(CUTOFFS)
    ]


def measure_ranking(model: PreparedModel, cohort: dict, sample_count: int, seed: int) -> dict:
    users, ptr, train = cohort["users"], cohort["train_ptr"], cohort["train_items"]
    sample = np.random.default_rng(seed).choice(len(users), min(sample_count, len(users)), replace=False)
    for i in sample[:5]:
        model.recommend_user(int(users[i]), set(train[ptr[i]:ptr[i + 1]].tolist()), 20)

    timings = []
    for i in sample:
        excluded = set(train[ptr[i]:ptr[i + 1]].tolist())
        start = perf_counter()
        model.recommend_user(int(users[i]), excluded, 20)
        timings.append((perf_counter() - start) * 1000)
    p50, p95 = np.percentile(timings, [50, 95])
    return {"top_k": 20, "samples": len(timings), "p50_ms": float(p50), "p95_ms": float(p95)}


def main() -> None:
    job_path, cohort_path, result_path = map(Path, sys.argv[1:])
    job = json.loads(job_path.read_text(encoding="utf-8"))
    spec = ModelSpec(**job["model"])
    model = load_model(spec, Path(job["root"]), tuple(job["shape"]))
    peak_mib = peak_process_mib()
    with np.load(cohort_path, allow_pickle=False) as pack:
        cohort = {key: pack[key] for key in pack.files}
    ranking = measure_ranking(model, cohort, job["benchmark_users"], job["seed"])
    quality = evaluate_quality(model, cohort, job["batch_size"])
    report = {
        "model_key": spec.key,
        "cold_load_ms": model.artifact_load_ms + model.propagation_ms,
        "inference_latency_ms": ranking["p50_ms"],
        "peak_rss_mb": peak_mib,
        "payload": {
            "artifact_sha256": spec.sha256,
            "quality": quality,
            "artifact_load_ms": model.artifact_load_ms,
            "propagation_ms": model.propagation_ms,
            "ranking": ranking,
        },
    }
    result_path.write_text(json.dumps(report, allow_nan=False), encoding="utf-8")


if __name__ == "__main__":
    main()
