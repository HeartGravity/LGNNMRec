import json
import os
import platform
import subprocess
import sys
from dataclasses import asdict
from pathlib import Path
from tempfile import TemporaryDirectory
from uuid import uuid4

import numpy as np
import scipy
from psycopg.rows import dict_row

from db.import_common import MODELS_DIR, ROOT, acquire_import_lock, connect, parser, settings, sha256

from ..inference.engine import ModelSpec
from ..repositories.evaluation import store_run
from ..repositories.models import list_models, model_catalog_shape
from .cohort import build_cohort
from .metrics import PROTOCOL, SPLITS


def choose_models(rows: list[dict], keys: list[str] | None) -> list[dict]:
    if keys is None:
        return [row for row in rows if row["is_online_enabled"]]
    rows_by_key = {row["model_key"]: row for row in rows}
    if len(set(keys)) != len(keys) or set(keys) - rows_by_key.keys():
        raise ValueError("Specify a list of distinct model keys registered in PostgreSQL")
    return [rows_by_key[key] for key in keys]


def runtime_info(threads: int, batch_size: int) -> dict:
    return {
        "platform": platform.system(), "release": platform.release(), "machine": platform.machine(),
        "processor": platform.processor(), "logical_cpus": os.cpu_count(), "blas_threads": threads,
        "batch_size": batch_size, "python": platform.python_version(),
        "numpy": np.__version__, "scipy": scipy.__version__,
        "peak_rss_scope": "cold_prepare_process",
    }


def evaluate(args, config) -> None:
    with connect(config) as conn:
        conn.row_factory = dict_row
        conn.execute("SET TRANSACTION ISOLATION LEVEL REPEATABLE READ READ ONLY")
        conn.execute("SET ROLE lightgnn_app")
        rows = choose_models(list_models(conn), args.models)
        if not rows:
            raise ValueError("No models selected")
        spec_list = [ModelSpec.from_registry(row) for row in rows]
        fingerprints = {row["metrics_json"].get("dataset_fingerprint") for row in rows}
        if len(fingerprints) != 1 or not all(fingerprints):
            raise ValueError("Selected models must share one registered dataset fingerprint")
        fingerprint = fingerprints.pop()
        shape = model_catalog_shape(conn)
        cohort, coverage = build_cohort(conn, args.split, args.sample_users, args.seed)

    run_id = str(uuid4())
    root = (ROOT / Path(config.get("LIGHTGNN_MODEL_DIR") or MODELS_DIR)).resolve()
    # The isolated process sets its BLAS limits before loading NumPy.
    worker_env = {
        **os.environ, "OPENBLAS_NUM_THREADS": str(args.threads),
        "MKL_NUM_THREADS": str(args.threads), "OMP_NUM_THREADS": str(args.threads),
    }
    reports = []
    with TemporaryDirectory(prefix="lightgnn-eval-") as folder:
        work = Path(folder)
        cohort_file = work / "cohort.npz"
        np.savez(cohort_file, **cohort)
        del cohort
        context = {
            "run_id": run_id, "protocol": PROTOCOL, "split": args.split, "cohort": coverage,
            "cohort_sha256": sha256(cohort_file), "dataset_fingerprint": fingerprint,
            "runtime": runtime_info(args.threads, args.batch_size),
        }
        job_path, result_path = work / "job.json", work / "result.json"
        print(f"Run {run_id}, split={args.split}, users={coverage['users']}/{coverage['eligible_users']}", flush=True)
        for spec in spec_list:
            job = {
                "model": asdict(spec), "root": str(root), "shape": shape, "seed": args.seed,
                "benchmark_users": args.benchmark_users, "batch_size": args.batch_size,
            }
            job_path.write_text(json.dumps(job), encoding="utf-8")
            print(f"Evaluating {spec.key} ...", flush=True)
            subprocess.run(
                [sys.executable, "-m", "backend.evaluation.worker", str(job_path), str(cohort_file), str(result_path)],
                env=worker_env, cwd=ROOT, check=True,
            )
            report = json.loads(result_path.read_text(encoding="utf-8"))
            report["payload"].update(context)
            reports.append(report)
            print(json.dumps({spec.key: report["payload"]["quality"], "top20": report["payload"]["ranking"]}), flush=True)

    if not args.dry_run:
        with connect(config) as conn:
            acquire_import_lock(conn)
            conn.row_factory = dict_row
            conn.execute("SET ROLE lightgnn_app")
            updated = choose_models(list_models(conn), [spec.key for spec in spec_list])
            if (
                [ModelSpec.from_registry(row) for row in updated] != spec_list
                or {row["metrics_json"].get("dataset_fingerprint") for row in updated} != {fingerprint}
            ):
                raise ValueError("Registered models changed during this run. Run the evaluation again.")
            store_run(conn, args.device_name, reports)
        print(f"Saved {len(reports)} benchmark rows for run {run_id}.", flush=True)


def main() -> None:
    options = parser("Evaluate registered FP16 models on one MovieLens split and record a comparable run.")
    options.add_argument("--models", nargs="+", metavar="KEY")
    options.add_argument("--split", choices=SPLITS, default="valid")
    options.add_argument("--sample-users", type=int, help="Evaluate a reproducible subset of eligible users")
    options.add_argument("--seed", type=int, default=42)
    options.add_argument("--benchmark-users", type=int, default=60)
    options.add_argument("--batch-size", type=int, default=128)
    options.add_argument("--threads", type=int, default=min(4, os.cpu_count() or 1))
    options.add_argument("--device-name", default=f"{platform.system()} CPU")
    options.add_argument("--dry-run", action="store_true", help="Calculate metrics without inserting a run")
    args = options.parse_args()
    if args.sample_users is not None and args.sample_users < 1:
        options.error("--sample-users must be positive")
    if args.seed < 0 or not 1 <= args.benchmark_users <= 10_000 or not 1 <= args.batch_size <= 512:
        options.error("Use a non-negative --seed, --benchmark-users between 1 and 10000 and --batch-size between 1 and 512")
    if not 1 <= args.threads <= (os.cpu_count() or 1) or not 1 <= len(args.device_name.strip()) <= 80:
        options.error("Use a valid CPU thread count and a device name of 1 to 80 characters")
    evaluate(args, settings(args.env_file))


if __name__ == "__main__":
    main()
