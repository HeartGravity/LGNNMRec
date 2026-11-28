"""
LightGNN 阶段一：紧凑稀疏模型多维度基准测试脚本 (benchmark_sparse.py)
输出标准 JSON 报告，可直接导入阶段 2 数据库与阶段 4 ECharts 可视化看板。
"""

import argparse
import gc
import json
import os
import pickle
import time
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

import numpy as np
import scipy.sparse as sp
import torch

try:
    import psutil
except ImportError:
    psutil = None

from export_sparse import sparse_propagate_scipy, unpack_compact_csr_to_dense


def get_rss_mb() -> float:
    if psutil is None:
        return -1.0
    return psutil.Process(os.getpid()).memory_info().rss / (1024 ** 2)


def load_exported_model(npz_path: Path) -> Tuple[Dict[str, Any], float]:
    """加载导出模型并返回冷启动加载耗时 (ms)"""
    t0 = time.perf_counter()
    pack = np.load(npz_path)
    n_u = int(pack["n_users"])
    n_i = int(pack["n_items"])
    dim = int(pack["dim"])
    gnn_layer = int(pack["gnn_layer"])
    residual = bool(pack["residual"])
    bipartite_half = bool(pack["bipartite_half"])

    all_emb = unpack_compact_csr_to_dense(
        tuple(pack["emb_shape"]),
        pack["emb_indptr"],
        pack["emb_indices"],
        pack["emb_data"],
        out_dtype=np.float32,
    )
    adj_csr = sp.csr_matrix(
        (pack["adj_data"].astype(np.float32), pack["adj_indices"], pack["adj_indptr"]),
        shape=tuple(pack["adj_shape"]),
    )
    load_ms = (time.perf_counter() - t0) * 1000.0
    return {
        "n_users": n_u,
        "n_items": n_i,
        "dim": dim,
        "gnn_layer": gnn_layer,
        "residual": residual,
        "bipartite_half": bipartite_half,
        "all_emb": all_emb,
        "emb_nnz": int(pack["emb_data"].size),
        "adj_csr": adj_csr,
        "adj_nnz": int(pack["adj_data"].size),
    }, load_ms


def compute_theoretical_flops(
    edge_nnz: int,
    emb_nnz: int,
    n_nodes: int,
    dim: int,
    n_layers: int,
    bipartite_half: bool,
) -> Dict[str, float]:
    """
    计算 L 层图传播理论 FLOPs（1 次乘加计 2 FLOPs）：
      - standard_spmm_flops: 假设每层使用剪枝后边集与稠密 D 维特征做 SpMM -> 2 * L * |E_dir| * d
      - sparse_emb_aware_l1_flops: 首层额外利用嵌入稀疏度 p_emb -> 2 * |E_dir| * (d * p_emb) + 2 * (L-1) * |E_dir| * d
    """
    dir_edges = edge_nnz * 2 if bipartite_half else edge_nnz
    p_emb = emb_nnz / max(n_nodes * dim, 1)
    std_flops = 2.0 * n_layers * dir_edges * dim
    l1_sparse_flops = 2.0 * dir_edges * (dim * p_emb) + 2.0 * max(n_layers - 1, 0) * dir_edges * dim
    return {
        "effective_directed_edges": int(dir_edges),
        "standard_gflops": round(std_flops / 1e9, 4),
        "sparse_emb_aware_gflops": round(l1_sparse_flops / 1e9, 4),
    }


def benchmark_cpu_full_graph(model: Dict[str, Any], agg: str, warmup: int = 2, runs: int = 5) -> Dict[str, float]:
    u_emb = model["all_emb"][: model["n_users"]]
    i_emb = model["all_emb"][model["n_users"] :]
    adj = model["adj_csr"]

    for _ in range(warmup):
        sparse_propagate_scipy(
            u_emb, i_emb, adj,
            n_layers=model["gnn_layer"], residual=model["residual"],
            agg=agg, bipartite_half=model["bipartite_half"],
        )

    times = []
    u_final, i_final = None, None
    for _ in range(runs):
        t0 = time.perf_counter()
        u_final, i_final = sparse_propagate_scipy(
            u_emb, i_emb, adj,
            n_layers=model["gnn_layer"], residual=model["residual"],
            agg=agg, bipartite_half=model["bipartite_half"],
        )
        times.append((time.perf_counter() - t0) * 1000.0)

    # 单用户全物品库 Top-20 打分延迟（CPU）
    rng = np.random.default_rng(123)
    test_uids = rng.choice(model["n_users"], size=200, replace=False)
    score_times = []
    for uid in test_uids:
        t0 = time.perf_counter()
        scores = i_final @ u_final[uid]
        _ = np.argpartition(scores, -20)[-20:]
        score_times.append((time.perf_counter() - t0) * 1000.0)

    return {
        "full_prop_p50_ms": round(float(np.percentile(times, 50)), 2),
        "full_prop_p95_ms": round(float(np.percentile(times, 95)), 2),
        "single_user_top20_p50_ms": round(float(np.percentile(score_times, 50)), 3),
        "single_user_top20_p95_ms": round(float(np.percentile(score_times, 95)), 3),
        "_u_final": u_final,
        "_i_final": i_final,
    }


def benchmark_gpu_full_graph(model: Dict[str, Any], agg: str, warmup: int = 5, runs: int = 20) -> Optional[Dict[str, float]]:
    if not torch.cuda.is_available():
        return None
    device = torch.device("cuda")
    torch.cuda.empty_cache()
    torch.cuda.reset_peak_memory_stats(device)

    adj = model["adj_csr"]
    # 若是 bipartite_half，拼回或用两个 CSR 乘
    if model["bipartite_half"]:
        R_t = torch.sparse_csr_tensor(
            torch.from_numpy(adj.indptr.astype(np.int64)),
            torch.from_numpy(adj.indices.astype(np.int64)),
            torch.from_numpy(adj.data.astype(np.float32)),
            size=adj.shape,
            device=device,
        )
        adj_T = adj.T.tocsr()
        RT_t = torch.sparse_csr_tensor(
            torch.from_numpy(adj_T.indptr.astype(np.int64)),
            torch.from_numpy(adj_T.indices.astype(np.int64)),
            torch.from_numpy(adj_T.data.astype(np.float32)),
            size=adj_T.shape,
            device=device,
        )
        eu0 = torch.from_numpy(model["all_emb"][: model["n_users"]]).to(device)
        ei0 = torch.from_numpy(model["all_emb"][model["n_users"] :]).to(device)

        def run_once():
            eu, ei = eu0, ei0
            us, is_ = [eu], [ei]
            for _ in range(model["gnn_layer"]):
                neu = torch.sparse.mm(R_t, ei)
                nei = torch.sparse.mm(RT_t, eu)
                if model["residual"]:
                    neu = neu + eu
                    nei = nei + ei
                eu, ei = neu, nei
                us.append(eu)
                is_.append(ei)
            if agg == "sum":
                return torch.stack(us, dim=0).sum(0), torch.stack(is_, dim=0).sum(0)
            return torch.stack(us, dim=0).mean(0), torch.stack(is_, dim=0).mean(0)
    else:
        A_t = torch.sparse_csr_tensor(
            torch.from_numpy(adj.indptr.astype(np.int64)),
            torch.from_numpy(adj.indices.astype(np.int64)),
            torch.from_numpy(adj.data.astype(np.float32)),
            size=adj.shape,
            device=device,
        )
        e0 = torch.from_numpy(model["all_emb"]).to(device)

        def run_once():
            e = e0
            es = [e]
            for _ in range(model["gnn_layer"]):
                ne = torch.sparse.mm(A_t, e)
                if model["residual"]:
                    ne = ne + e
                e = ne
                es.append(e)
            return torch.stack(es, dim=0).sum(0) if agg == "sum" else torch.stack(es, dim=0).mean(0)

    with torch.no_grad():
        for _ in range(warmup):
            _ = run_once()
        torch.cuda.synchronize(device)

        times = []
        for _ in range(runs):
            t0 = time.perf_counter()
            _ = run_once()
            torch.cuda.synchronize(device)
            times.append((time.perf_counter() - t0) * 1000.0)

    peak_vram_mb = torch.cuda.max_memory_allocated(device) / (1024 ** 2)
    del adj
    torch.cuda.empty_cache()
    return {
        "full_prop_p50_ms": round(float(np.percentile(times, 50)), 2),
        "full_prop_p95_ms": round(float(np.percentile(times, 95)), 2),
        "peak_vram_mb": round(float(peak_vram_mb), 2),
    }


def benchmark_local_ego_propagation(
    model: Dict[str, Any],
    agg: str,
    sample_users: int = 30,
) -> Dict[str, float]:
    """
    模拟在线增量更新 / 端侧局部传播：
    对抽样用户执行 L-hop 局部子图扩展并计算该用户更新后的最终嵌入。
    直观展示 6 层 Teacher 的邻居爆炸 vs 2 层剪枝 Student 的毫秒级响应。
    """
    adj = model["adj_csr"]
    if model["bipartite_half"]:
        # 构造双向完整矩阵供 BFS 邻域采样
        n_u, n_i = model["n_users"], model["n_items"]
        adj = sp.bmat([[None, adj], [adj.T, None]], format="csr")

    n_u = model["n_users"]
    L = model["gnn_layer"]
    all_emb = model["all_emb"]
    rng = np.random.default_rng(7)
    uids = rng.choice(n_u, size=min(sample_users, n_u), replace=False)

    latencies, sub_nodes_list, sub_edges_list = [], [], []
    indptr, indices = adj.indptr, adj.indices

    for uid in uids:
        t0 = time.perf_counter()
        # 1) BFS 扩展 L-hop 节点集合
        frontier = np.array([uid], dtype=np.int32)
        visited = {int(uid)}
        for _ in range(L):
            next_nodes = []
            for node in frontier:
                nbrs = indices[indptr[node] : indptr[node + 1]]
                if nbrs.size > 0:
                    next_nodes.append(nbrs)
            if not next_nodes:
                break
            cand = np.unique(np.concatenate(next_nodes))
            new_nodes = [int(x) for x in cand if int(x) not in visited]
            if not new_nodes:
                break
            visited.update(new_nodes)
            frontier = np.array(new_nodes, dtype=np.int32)

        sub_nodes = np.fromiter(visited, dtype=np.int32)
        sub_nodes.sort()
        sub_adj = adj[sub_nodes, :][:, sub_nodes]
        sub_emb = all_emb[sub_nodes]

        # 2) 在诱导子图上执行 L 层传播
        e = sub_emb
        acc = e.copy()
        for _ in range(L):
            ne = sub_adj.dot(e)
            if model["residual"]:
                ne = ne + e
            e = ne
            acc += e
        if agg == "mean":
            acc /= (L + 1)

        latencies.append((time.perf_counter() - t0) * 1000.0)
        sub_nodes_list.append(len(sub_nodes))
        sub_edges_list.append(int(sub_adj.nnz))

    return {
        "avg_lhop_nodes": round(float(np.mean(sub_nodes_list)), 1),
        "avg_lhop_edges": round(float(np.mean(sub_edges_list)), 1),
        "ego_update_p50_ms": round(float(np.percentile(latencies, 50)), 2),
        "ego_update_p95_ms": round(float(np.percentile(latencies, 95)), 2),
    }


def evaluate_sampled_metrics(
    u_final: np.ndarray,
    i_final: np.ndarray,
    trn_mat: sp.csr_matrix,
    tst_mat: sp.csr_matrix,
    topk: int = 20,
    max_users: int = 2000,
) -> Dict[str, float]:
    """在测试集抽样（或全量）复核 Recall@20 / NDCG@20，确保导出压缩未引入精度退化"""
    tst_csr = tst_mat.tocsr()
    trn_csr = trn_mat.tocsr()
    valid_users = np.where(np.diff(tst_csr.indptr) > 0)[0]
    if max_users > 0 and len(valid_users) > max_users:
        rng = np.random.default_rng(2025)
        valid_users = rng.choice(valid_users, size=max_users, replace=False)

    recalls, ndcgs = [], []
    discounts = 1.0 / np.log2(np.arange(2, topk + 2))

    batch_size = 256
    for start in range(0, len(valid_users), batch_size):
        batch_u = valid_users[start : start + batch_size]
        scores = u_final[batch_u] @ i_final.T
        for idx, uid in enumerate(batch_u):
            # 屏蔽训练集已交互物品
            trn_items = trn_csr.indices[trn_csr.indptr[uid] : trn_csr.indptr[uid + 1]]
            scores[idx, trn_items] = -1e9
            gt_items = set(tst_csr.indices[tst_csr.indptr[uid] : tst_csr.indptr[uid + 1]].tolist())
            if not gt_items:
                continue
            top_idx = np.argpartition(scores[idx], -topk)[-topk:]
            top_idx = top_idx[np.argsort(-scores[idx, top_idx])]

            hits = [1.0 if int(it) in gt_items else 0.0 for it in top_idx]
            recalls.append(sum(hits) / len(gt_items))
            dcg = float(np.sum(np.array(hits) * discounts))
            idcg = float(np.sum(discounts[: min(len(gt_items), topk)]))
            ndcgs.append(dcg / idcg if idcg > 0 else 0.0)

    return {
        "eval_users": len(recalls),
        f"recall@{topk}": round(float(np.mean(recalls)), 5),
        f"ndcg@{topk}": round(float(np.mean(ndcgs)), 5),
    }


def main() -> None:
    parser = argparse.ArgumentParser(description="LightGNN 阶段一基准测试脚本")
    parser.add_argument("--exported-root", type=str, default="./exported_models", help="export_sparse.py 输出根目录")
    parser.add_argument("--dtype", type=str, default="fp16", choices=["fp32", "fp16"], help="评测的导出文件精度")
    parser.add_argument("--trn-mat", type=str, default=None, help="可选：trnMat.pkl，用于复核 Recall/NDCG")
    parser.add_argument("--tst-mat", type=str, default=None, help="可选：tstMat.pkl，用于复核 Recall/NDCG")
    parser.add_argument("--eval-users", type=int, default=2000, help="精度复核抽样用户数（0 表示全量）")
    parser.add_argument("--skip-ego", action="store_true", help="跳过 L-hop 局部子图压测")
    parser.add_argument("--out-json", type=str, default="./exported_models/benchmark_report.json")
    args = parser.parse_args()

    trn_mat, tst_mat = None, None
    if args.trn_mat and args.tst_mat:
        with open(args.trn_mat, "rb") as f:
            trn_mat = pickle.load(f)
        with open(args.tst_mat, "rb") as f:
            tst_mat = pickle.load(f)

    root = Path(args.exported_root)
    model_dirs = sorted([p for p in root.iterdir() if p.is_dir() and (p / "meta.json").exists()])
    if not model_dirs:
        raise FileNotFoundError(f"在 {root} 下未找到任何包含 meta.json 的导出模型目录。")

    report: List[Dict[str, Any]] = []
    for mdir in model_dirs:
        with open(mdir / "meta.json", "r", encoding="utf-8") as f:
            meta = json.load(f)
        npz_path = mdir / f"model_{args.dtype}.npz"
        if not npz_path.exists():
            print(f"[Skip] {mdir.name} 缺少 {npz_path.name}")
            continue

        print(f"\n=== Benchmarking {meta['name']} ({args.dtype}) ===")
        gc.collect()
        rss_before = get_rss_mb()
        model, load_ms = load_exported_model(npz_path)
        rss_after = get_rss_mb()

        flops = compute_theoretical_flops(
            model["adj_nnz"], model["emb_nnz"],
            model["n_users"] + model["n_items"], model["dim"],
            model["gnn_layer"], model["bipartite_half"],
        )
        cpu_res = benchmark_cpu_full_graph(model, agg=meta["agg"])
        u_final = cpu_res.pop("_u_final")
        i_final = cpu_res.pop("_i_final")

        gpu_res = benchmark_gpu_full_graph(model, agg=meta["agg"])
        ego_res = None if args.skip_ego else benchmark_local_ego_propagation(model, agg=meta["agg"])

        acc_res = None
        if trn_mat is not None and tst_mat is not None:
            acc_res = evaluate_sampled_metrics(
                u_final, i_final, trn_mat, tst_mat, topk=20, max_users=args.eval_users
            )

        entry = {
            "name": meta["name"],
            "stage": meta["stage"],
            "gnn_layer": meta["gnn_layer"],
            "dtype": args.dtype,
            "raw_ckpt_mb": meta["raw_ckpt_mb"],
            "exported_disk_mb": round(os.path.getsize(npz_path) / 1024**2, 3),
            "emb_preserve_ratio": meta["emb_preserve_ratio"],
            "edge_preserve_ratio": meta["edge_preserve_ratio"],
            "cold_load_ms": round(load_ms, 2),
            "cpu_rss_delta_mb": round(max(rss_after - rss_before, 0.0), 2) if rss_before >= 0 else None,
            "flops": flops,
            "cpu_benchmark": cpu_res,
            "gpu_benchmark": gpu_res,
            "local_ego_benchmark": ego_res,
            "accuracy_check": acc_res,
            "mobile_assets": meta.get("mobile"),
        }
        report.append(entry)
        print(json.dumps(entry, indent=2, ensure_ascii=False))

    out_path = Path(args.out_json)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    with open(out_path, "w", encoding="utf-8") as f:
        json.dump(
            {
                "generated_at": time.strftime("%Y-%m-%d %H:%M:%S"),
                "device_gpu": torch.cuda.get_device_name(0) if torch.cuda.is_available() else "CPU-only",
                "models": report,
            },
            f,
            indent=2,
            ensure_ascii=False,
        )
    print(f"\n[Done] 完整基准报告已写入: {out_path}")


if __name__ == "__main__":
    main()