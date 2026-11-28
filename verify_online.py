"""
收尾精准校验脚本
1. 独立子进程测量每个模型的真实冷启动 CPU RSS 增量（彻底消除进程内存池复用导致的 0.0 MB 假象）
2. 使用 RTX 4090 GPU 对全部测试集用户做 100% 全量精确 Recall@20 / NDCG@20 复核（核实 Teacher 0.1396 vs 0.1452 差异）
"""

import argparse
import json
import os
import pickle
import subprocess
import sys
import time
from pathlib import Path

import numpy as np
import psutil
import scipy.sparse as sp
import torch

from export_sparse import unpack_compact_csr_to_dense


def measure_rss_in_worker(npz_path: str) -> None:
    """子进程入口：仅加载单个模型并打印准确 RSS 增量（含稀疏原始态与解包工作态）"""
    proc = psutil.Process(os.getpid())
    rss0 = proc.memory_info().rss / (1024 ** 2)

    pack = np.load(npz_path)
    # 仅常驻紧凑稀疏数组（近似端侧/紧凑内存占用）
    emb_indptr, emb_indices, emb_data = pack["emb_indptr"], pack["emb_indices"], pack["emb_data"]
    adj_indptr, adj_indices, adj_data = pack["adj_indptr"], pack["adj_indices"], pack["adj_data"]
    sparse_bytes_mb = (
        emb_indptr.nbytes + emb_indices.nbytes + emb_data.nbytes
        + adj_indptr.nbytes + adj_indices.nbytes + adj_data.nbytes
    ) / (1024 ** 2)
    rss_sparse = proc.memory_info().rss / (1024 ** 2)

    # 解包为 FP32 稠密嵌入 + SciPy CSR（服务端推理工作态）
    all_emb = unpack_compact_csr_to_dense(
        tuple(pack["emb_shape"]), emb_indptr, emb_indices, emb_data, out_dtype=np.float32
    )
    adj_csr = sp.csr_matrix(
        (adj_data.astype(np.float32), adj_indices, adj_indptr),
        shape=tuple(pack["adj_shape"]),
    )
    rss_working = proc.memory_info().rss / (1024 ** 2)
    _ = all_emb.shape, adj_csr.nnz  # 防止提前回收

    print(json.dumps({
        "sparse_array_mb": round(sparse_bytes_mb, 3),
        "rss_sparse_delta_mb": round(max(rss_sparse - rss0, 0.0), 2),
        "rss_working_delta_mb": round(max(rss_working - rss0, 0.0), 2),
    }))


@torch.no_grad()
def evaluate_full_gpu(
    npz_path: Path,
    agg: str,
    trn_csr: sp.csr_matrix,
    tst_csr: sp.csr_matrix,
    batch_size: int = 1024,
    topk: int = 20,
) -> dict:
    """使用 GPU 执行 100% 全量测试集 Recall@20 / NDCG@20 复核"""
    device = torch.device("cuda" if torch.cuda.is_available() else "cpu")
    pack = np.load(npz_path)
    n_u = int(pack["n_users"])
    n_i = int(pack["n_items"])
    gnn_layer = int(pack["gnn_layer"])
    residual = bool(pack["residual"])

    all_emb = unpack_compact_csr_to_dense(
        tuple(pack["emb_shape"]), pack["emb_indptr"], pack["emb_indices"], pack["emb_data"], out_dtype=np.float32
    )
    adj_t = torch.sparse_csr_tensor(
        torch.from_numpy(pack["adj_indptr"].astype(np.int64)),
        torch.from_numpy(pack["adj_indices"].astype(np.int64)),
        torch.from_numpy(pack["adj_data"].astype(np.float32)),
        size=tuple(int(x) for x in pack["adj_shape"]),
        device=device,
    )
    e = torch.from_numpy(all_emb).to(device)
    acc = e.clone()
    for _ in range(gnn_layer):
        ne = torch.sparse.mm(adj_t, e)
        if residual:
            ne = ne + e
        e = ne
        acc += e
    if agg == "mean":
        acc /= (gnn_layer + 1)

    u_final = acc[:n_u]
    i_final = acc[n_u:]
    del adj_t, e, acc
    if device.type == "cuda":
        torch.cuda.empty_cache()

    valid_users = np.where(np.diff(tst_csr.indptr) > 0)[0]
    discounts = 1.0 / np.log2(np.arange(2, topk + 2))
    total_recall, total_ndcg = 0.0, 0.0

    for st in range(0, len(valid_users), batch_size):
        bu = valid_users[st : st + batch_size]
        scores = u_final[torch.from_numpy(bu).to(device)] @ i_final.T
        # 屏蔽训练集已交互物品
        trn_sub = trn_csr[bu].tocoo()
        scores[
            torch.from_numpy(trn_sub.row).long().to(device),
            torch.from_numpy(trn_sub.col).long().to(device),
        ] = -1e9
        _, top_idx = torch.topk(scores, topk, dim=1)
        top_np = top_idx.cpu().numpy()

        for row_i, uid in enumerate(bu):
            gt = set(tst_csr.indices[tst_csr.indptr[uid] : tst_csr.indptr[uid + 1]].tolist())
            hits = [1.0 if int(it) in gt else 0.0 for it in top_np[row_i]]
            total_recall += sum(hits) / len(gt)
            dcg = float(np.sum(np.array(hits) * discounts))
            idcg = float(np.sum(discounts[: min(len(gt), topk)]))
            total_ndcg += (dcg / idcg) if idcg > 0 else 0.0

    n_eval = len(valid_users)
    return {
        "eval_users": int(n_eval),
        f"recall@{topk}": round(total_recall / n_eval, 5),
        f"ndcg@{topk}": round(total_ndcg / n_eval, 5),
    }


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--worker-npz", type=str, default=None, help="内部子进程模式，无需手动传")
    parser.add_argument("--exported-root", type=str, default="./exported_models_online")
    parser.add_argument("--dtype", type=str, default="fp16", choices=["fp32", "fp16"])
    parser.add_argument("--trn-mat", type=str, default="./Datasets/sparse_ml20m/trnMat.pkl")
    parser.add_argument("--tst-mat", type=str, default="./Datasets/sparse_ml20m/tstMat.pkl")
    parser.add_argument("--out-json", type=str, default="./exported_models_online/verify_online_exact.json")
    args = parser.parse_args()

    if args.worker_npz:
        measure_rss_in_worker(args.worker_npz)
        return

    with open(args.trn_mat, "rb") as f:
        trn_csr = (pickle.load(f) != 0).astype(np.float32).tocsr()
    with open(args.tst_mat, "rb") as f:
        tst_csr = (pickle.load(f) != 0).astype(np.float32).tocsr()

    root = Path(args.exported_root)
    model_dirs = sorted([p for p in root.iterdir() if p.is_dir() and (p / "meta.json").exists()])

    results = []
    for mdir in model_dirs:
        with open(mdir / "meta.json", "r", encoding="utf-8") as f:
            meta = json.load(f)
        npz_path = mdir / f"model_{args.dtype}.npz"
        if not npz_path.exists():
            continue

        # 1. 独立子进程测真实 RSS
        out = subprocess.check_output(
            [sys.executable, __file__, "--worker-npz", str(npz_path)], text=True
        ).strip()
        mem_info = json.loads(out.splitlines()[-1])

        # 2. GPU 全量测试集精度复核
        t0 = time.perf_counter()
        acc_full = evaluate_full_gpu(npz_path, meta["agg"], trn_csr, tst_csr)
        eval_s = round(time.perf_counter() - t0, 2)

        row = {
            "name": meta["name"],
            "dtype": args.dtype,
            "exported_disk_mb": round(os.path.getsize(npz_path) / 1024**2, 3),
            "memory_isolated": mem_info,
            "full_accuracy": acc_full,
            "eval_time_sec": eval_s,
        }
        results.append(row)
        print(
            f"[{meta['name']:18s}] disk={row['exported_disk_mb']:6.2f} MB | "
            f"sparse_ram={mem_info['sparse_array_mb']:6.2f} MB, rss_work={mem_info['rss_working_delta_mb']:6.2f} MB | "
            f"FULL Recall@20={acc_full['recall@20']:.5f}, NDCG@20={acc_full['ndcg@20']:.5f} ({eval_s}s)"
        )

    with open(args.out_json, "w", encoding="utf-8") as f:
        json.dump(results, f, indent=2, ensure_ascii=False)
    print(f"\n[Done] 已写入: {args.out_json}")


if __name__ == "__main__":
    main()