#!/usr/bin/env python3
"""
Convert preprocessed MovieLens-20M (.npz + manifest.json from LightGCN's movielens.py)
into LightGNN's sparse matrix format (trnMat.pkl, tstMat.pkl), with multi-stage
data integrity and consistency verification.

Usage:
    python convert_ml20m_to_lightgnn.py \
        --input-dir /path/to/lightgcn/data/ml-20m \
        --output-dir /root/autodl-tmp/LightGNN/Datasets/ml-20m

Optional raw CSV cross-verification:
    python convert_ml20m_to_lightgnn.py \
        --input-dir /path/to/lightgcn/data/ml-20m \
        --output-dir /root/autodl-tmp/LightGNN/Datasets/ml-20m \
        --raw-dir /path/to/raw/ml-20m
"""

import argparse
import hashlib
import json
import pickle
from pathlib import Path
from typing import Optional, Tuple

import numpy as np
import pandas as pd
import scipy.sparse as sp


def compute_sha256(file_path: Path) -> str:
    digest = hashlib.sha256()
    with open(file_path, "rb") as f:
        for chunk in iter(lambda: f.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def verify_source_manifest(input_dir: Path) -> dict:
    """Step 1: Verify source .npz files against manifest.json checksums and counts."""
    manifest_path = input_dir / "manifest.json"
    if not manifest_path.is_file():
        raise FileNotFoundError(f"Missing manifest.json in {input_dir}")

    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    if manifest.get("schema_version") != 1:
        raise ValueError(f"Unsupported schema_version: {manifest.get('schema_version')}")

    print(f"[1/4] Verifying source manifest for dataset='{manifest['dataset']}'...")
    for split in ("train", "valid", "test"):
        npz_path = input_dir / f"{split}.npz"
        if not npz_path.is_file():
            raise FileNotFoundError(f"Missing {npz_path}")

        actual_sha = compute_sha256(npz_path)
        expected_sha = manifest["split_sha256"][split]
        if actual_sha != expected_sha:
            raise ValueError(
                f"SHA-256 mismatch for {split}.npz!\n"
                f"  Expected: {expected_sha}\n"
                f"  Actual:   {actual_sha}"
            )

        with np.load(npz_path, allow_pickle=False) as data:
            users = data["user"]
            items = data["item"]
            expected_count = manifest["split_counts"][split]
            if len(users) != expected_count or len(items) != expected_count:
                raise ValueError(
                    f"Row count mismatch in {split}.npz: got {len(users)}, expected {expected_count}"
                )

    print(
        f"  -> OK: SHA-256 and interaction counts verified "
        f"(users={manifest['n_users']}, items={manifest['n_items']}, "
        f"train={manifest['split_counts']['train']}, "
        f"valid={manifest['split_counts']['valid']}, "
        f"test={manifest['split_counts']['test']})."
    )
    return manifest


def load_split_arrays(input_dir: Path, split: str) -> Tuple[np.ndarray, np.ndarray]:
    with np.load(input_dir / f"{split}.npz", allow_pickle=False) as data:
        users = data["user"].astype(np.int64)
        items = data["item"].astype(np.int64)
    return users, items


def build_coo_matrix(
    users: np.ndarray, items: np.ndarray, n_users: int, n_items: int
) -> sp.coo_matrix:
    """Build a canonical float32 scipy.sparse.coo_matrix with explicit shape."""
    if len(users) == 0:
        raise ValueError("Cannot build sparse matrix from empty interaction arrays.")
    if users.min() < 0 or users.max() >= n_users:
        raise ValueError(f"User index out of bounds [0, {n_users - 1}].")
    if items.min() < 0 or items.max() >= n_items:
        raise ValueError(f"Item index out of bounds [0, {n_items - 1}].")

    # Convert via CSR to sort indices and detect any accidental duplicate pairs
    csr = sp.csr_matrix(
        (np.ones(len(users), dtype=np.float32), (users, items)),
        shape=(n_users, n_items),
        dtype=np.float32,
    )
    if csr.nnz != len(users):
        raise ValueError(
            f"Duplicate (user, item) pairs detected: input={len(users)}, unique nnz={csr.nnz}"
        )
    return csr.tocoo()


def simulate_lightgnn_load(pkl_path: Path) -> sp.coo_matrix:
    """Exact replica of LightGNN's DataHandler.loadOneFile()."""
    with open(pkl_path, "rb") as fs:
        ret = (pickle.load(fs) != 0).astype(np.float32)
    if type(ret) != sp.coo_matrix:
        ret = sp.coo_matrix(ret)
    return ret


def verify_pkl_consistency(
    trn_pkl: Path,
    tst_pkl: Path,
    expected_trn_users: np.ndarray,
    expected_trn_items: np.ndarray,
    expected_tst_users: np.ndarray,
    expected_tst_items: np.ndarray,
    n_users: int,
    n_items: int,
) -> Tuple[sp.coo_matrix, sp.coo_matrix]:
    """Step 3: Reload .pkl files using LightGNN's loader and verify exact equivalence."""
    print("[3/4] Reloading .pkl files via LightGNN loader and verifying exact equivalence...")

    trn_mat = simulate_lightgnn_load(trn_pkl)
    tst_mat = simulate_lightgnn_load(tst_pkl)

    # 1. Shape & dtype checks
    assert trn_mat.shape == (n_users, n_items), f"trnMat shape {trn_mat.shape} != {(n_users, n_items)}"
    assert tst_mat.shape == (n_users, n_items), f"tstMat shape {tst_mat.shape} != {(n_users, n_items)}"
    assert trn_mat.dtype == np.float32, f"trnMat dtype {trn_mat.dtype} != float32"
    assert tst_mat.dtype == np.float32, f"tstMat dtype {tst_mat.dtype} != float32"

    # 2. Value integrity checks
    assert np.all(trn_mat.data == 1.0), "trnMat contains non-binary values!"
    assert np.all(tst_mat.data == 1.0), "tstMat contains non-binary values!"
    assert not np.isnan(trn_mat.data).any() and not np.isinf(trn_mat.data).any()
    assert not np.isnan(tst_mat.data).any() and not np.isinf(tst_mat.data).any()

    # 3. Exact coordinate pair matching (sorted lexicographically)
    def sort_pairs(u: np.ndarray, i: np.ndarray) -> np.ndarray:
        order = np.lexsort((i, u))
        return np.column_stack((u[order], i[order]))

    actual_trn_pairs = sort_pairs(trn_mat.row.astype(np.int64), trn_mat.col.astype(np.int64))
    target_trn_pairs = sort_pairs(expected_trn_users, expected_trn_items)
    if not np.array_equal(actual_trn_pairs, target_trn_pairs):
        raise AssertionError("Mismatch between train .npz pairs and reloaded trnMat.pkl pairs!")

    actual_tst_pairs = sort_pairs(tst_mat.row.astype(np.int64), tst_mat.col.astype(np.int64))
    target_tst_pairs = sort_pairs(expected_tst_users, expected_tst_items)
    if not np.array_equal(actual_tst_pairs, target_tst_pairs):
        raise AssertionError("Mismatch between test .npz pairs and reloaded tstMat.pkl pairs!")

    # 4. Disjointness (zero data leakage between train and test)
    overlap = trn_mat.tocsr().multiply(tst_mat.tocsr()).nnz
    assert overlap == 0, f"Data leakage detected: {overlap} overlapping edges between trnMat and tstMat!"

    # 5. Warm-start degree check (prevents 0-degree issues in LightGNN)
    user_deg = np.asarray(trn_mat.tocsr().sum(axis=1)).ravel()
    item_deg = np.asarray(trn_mat.tocsr().sum(axis=0)).ravel()
    assert np.all(user_deg > 0), f"Found {(user_deg == 0).sum()} users with 0 training interactions!"
    assert np.all(item_deg > 0), f"Found {(item_deg == 0).sum()} items with 0 training interactions!"

    density = trn_mat.nnz / (n_users * n_items)
    print(
        f"  -> OK: Exact coordinate parity verified!\n"
        f"     trnMat: shape={trn_mat.shape}, nnz={trn_mat.nnz:,}, density={density:.6f}\n"
        f"     tstMat: shape={tst_mat.shape}, nnz={tst_mat.nnz:,}, overlap=0"
    )
    return trn_mat, tst_mat


def verify_against_raw_csv(
    input_dir: Path,
    raw_dir: Path,
    trn_mat: sp.coo_matrix,
    tst_mat: sp.coo_matrix,
    manifest: dict,
) -> None:
    """Step 4 (Optional): Cross-check converted .pkl edges against original ratings.csv."""
    ratings_path = raw_dir / "ratings.csv"
    user_map_path = input_dir / "user_map.csv"
    movie_map_path = input_dir / "movie_map.csv"

    for p in (ratings_path, user_map_path, movie_map_path):
        if not p.is_file():
            raise FileNotFoundError(f"Required file for raw verification missing: {p}")

    print(f"[4/4] Cross-checking converted .pkl edges against raw {ratings_path}...")
    user_map = pd.read_csv(user_map_path).sort_values("user_idx")
    movie_map = pd.read_csv(movie_map_path).sort_values("item_idx")

    idx_to_uid = user_map["user_id"].to_numpy(dtype=np.int64)
    idx_to_mid = movie_map["movie_id"].to_numpy(dtype=np.int64)

    # Load raw ratings and deduplicate with latest timestamp (same rule as movielens.py)
    raw_df = pd.read_csv(
        ratings_path,
        usecols=["userId", "movieId", "rating", "timestamp"],
        dtype={"userId": "int64", "movieId": "int64", "rating": "float32", "timestamp": "int64"},
    )
    raw_df = raw_df.sort_values("timestamp", kind="stable").drop_duplicates(
        ["userId", "movieId"], keep="last"
    )
    threshold = float(manifest["positive_threshold"])
    pos_df = raw_df[raw_df["rating"] >= threshold]

    # Build lookup index on (userId, movieId)
    raw_lookup = pos_df.set_index(["userId", "movieId"])[["rating", "timestamp"]]

    def check_split(mat: sp.coo_matrix, split_name: str) -> pd.Series:
        orig_u = idx_to_uid[mat.row]
        orig_i = idx_to_mid[mat.col]
        query_idx = pd.MultiIndex.from_arrays([orig_u, orig_i], names=["userId", "movieId"])
        matched = raw_lookup.reindex(query_idx)
        missing = matched["rating"].isna().sum()
        if missing > 0:
            raise AssertionError(
                f"{missing} edges in {split_name} do not exist as positive ratings (>= {threshold}) in ratings.csv!"
            )
        return pd.Series(matched["timestamp"].to_numpy(), index=mat.row)

    trn_ts = check_split(trn_mat, "trnMat.pkl")
    tst_ts = check_split(tst_mat, "tstMat.pkl")

    # Verify temporal ordering per user: max(train timestamp) <= min(test timestamp)
    max_trn_ts = trn_ts.groupby(level=0).max()
    min_tst_ts = tst_ts.groupby(level=0).min()
    common_users = max_trn_ts.index.intersection(min_tst_ts.index)
    violations = (max_trn_ts.loc[common_users] > min_tst_ts.loc[common_users]).sum()
    if violations > 0:
        raise AssertionError(f"Temporal split violation found for {violations} users!")

    print(
        f"  -> OK: All {trn_mat.nnz + tst_mat.nnz:,} edges verified against raw ratings.csv "
        f"(all ratings >= {threshold}, 0 temporal split violations)."
    )


def convert(
    input_dir: Path,
    output_dir: Path,
    merge_valid: bool = False,
    raw_dir: Optional[Path] = None,
) -> None:
    manifest = verify_source_manifest(input_dir)
    n_users = int(manifest["n_users"])
    n_items = int(manifest["n_items"])

    print("[2/4] Converting .npz splits to scipy.sparse.coo_matrix (.pkl)...")
    trn_u, trn_i = load_split_arrays(input_dir, "train")
    val_u, val_i = load_split_arrays(input_dir, "valid")
    tst_u, tst_i = load_split_arrays(input_dir, "test")

    if merge_valid:
        print("  -> --merge-valid enabled: combining train.npz + valid.npz into trnMat.pkl")
        trn_u = np.concatenate([trn_u, val_u])
        trn_i = np.concatenate([trn_i, val_i])

    trn_coo = build_coo_matrix(trn_u, trn_i, n_users, n_items)
    tst_coo = build_coo_matrix(tst_u, tst_i, n_users, n_items)
    val_coo = build_coo_matrix(val_u, val_i, n_users, n_items)

    output_dir.mkdir(parents=True, exist_ok=True)
    trn_pkl = output_dir / "trnMat.pkl"
    tst_pkl = output_dir / "tstMat.pkl"
    val_pkl = output_dir / "valMat.pkl"

    with open(trn_pkl, "wb") as f:
        pickle.dump(trn_coo, f, protocol=pickle.HIGHEST_PROTOCOL)
    with open(tst_pkl, "wb") as f:
        pickle.dump(tst_coo, f, protocol=pickle.HIGHEST_PROTOCOL)
    if not merge_valid:
        with open(val_pkl, "wb") as f:
            pickle.dump(val_coo, f, protocol=pickle.HIGHEST_PROTOCOL)

    print(f"  -> Saved: {trn_pkl}")
    print(f"  -> Saved: {tst_pkl}")
    if not merge_valid:
        print(f"  -> Saved: {val_pkl} (backup validation split)")

    trn_reloaded, tst_reloaded = verify_pkl_consistency(
        trn_pkl=trn_pkl,
        tst_pkl=tst_pkl,
        expected_trn_users=trn_u,
        expected_trn_items=trn_i,
        expected_tst_users=tst_u,
        expected_tst_items=tst_i,
        n_users=n_users,
        n_items=n_items,
    )

    if raw_dir is not None:
        verify_against_raw_csv(input_dir, raw_dir, trn_reloaded, tst_reloaded, manifest)
    else:
        print("[4/4] Raw CSV cross-check skipped (pass --raw-dir to enable end-to-end CSV verification).")

    print("\nConversion and verification completed successfully!")


def main():
    parser = argparse.ArgumentParser(
        description="Convert MovieLens-20M .npz splits into LightGNN .pkl sparse matrices with verification."
    )
    parser.add_argument(
        "--input-dir",
        type=Path,
        required=True,
        help="Directory containing train.npz, valid.npz, test.npz, and manifest.json",
    )
    parser.add_argument(
        "--output-dir",
        type=Path,
        required=True,
        help="Target LightGNN dataset directory (e.g., ./Datasets/ml-20m)",
    )
    parser.add_argument(
        "--merge-valid",
        action="store_true",
        help="Merge valid.npz into trnMat.pkl (default: False, keeps strict train/test separation)",
    )
    parser.add_argument(
        "--raw-dir",
        type=Path,
        default=None,
        help="Optional path to raw MovieLens directory (containing ratings.csv) for end-to-end verification",
    )
    args = parser.parse_args()
    convert(
        input_dir=args.input_dir.resolve(),
        output_dir=args.output_dir.resolve(),
        merge_valid=args.merge_valid,
        raw_dir=args.raw_dir.resolve() if args.raw_dir else None,
    )


if __name__ == "__main__":
    main()
