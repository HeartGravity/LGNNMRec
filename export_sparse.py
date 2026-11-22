"""
紧凑稀疏模型导出脚本
"""

import argparse
import json
import os
import pickle
import sys
from pathlib import Path
from typing import Any, Dict, Optional, Tuple

import numpy as np
import scipy.sparse as sp
import torch


def safe_torch_load(path: str, map_location: str = "cpu") -> Any:
    original_argv = sys.argv
    # 临时截断 sys.argv，只保留脚本名，防止原模型代码顶层的 parse_args() 崩溃
    sys.argv = [sys.argv[0]]
    
    try:
        try:
            return torch.load(path, map_location=map_location, weights_only=False)
        except TypeError:
            return torch.load(path, map_location=map_location)
    finally:
        # 恢复当前的 sys.argv
        sys.argv = original_argv

def inspect_checkpoint(ckpt_path: str) -> None:
    ckpt = safe_torch_load(ckpt_path, map_location="cpu")
    print(f"=== Inspecting: {ckpt_path} ({os.path.getsize(ckpt_path) / 1024**2:.2f} MB) ===")
    print(f"Top-level type: {type(ckpt)}")
    if isinstance(ckpt, dict):
        print(f"Top-level keys: {list(ckpt.keys())}")
        obj = ckpt.get("model", ckpt)
    else:
        obj = ckpt

    if isinstance(obj, torch.nn.Module):
        print(f"  model type: {type(obj)}")
        for k, v in obj.state_dict().items():
            nz = int((v.abs() > 0).sum().item()) if v.numel() > 0 else 0
            ratio = (nz / v.numel() * 100.0) if v.numel() > 0 else 0.0
            print(f"  {k:34s} shape={tuple(v.shape)} dtype={v.dtype} nnz={nz:,}/{v.numel():,} ({ratio:.2f}%)")
    elif isinstance(obj, dict):
        for k, v in obj.items():
            if torch.is_tensor(v):
                nz = int((v.abs() > 0).sum().item())
                print(f"  {k:34s} shape={tuple(v.shape)} dtype={v.dtype} nnz={nz:,}/{v.numel():,}")


def load_base_adj_with_self_loop(trn_mat_path: str) -> sp.csr_matrix:
    """
    严格复现 DataHandler.py::makeTorchAdj 的图构建逻辑：
      A_bi = [[0, R], [R^T, 0]] (二值化) -> A_hat = A_bi + I -> D^{-1/2} A_hat D^{-1/2}
    CSR 排序后的非零顺序与 torch_sparse.SparseTensor.csr() 完全一致。
    """
    with open(trn_mat_path, "rb") as f:
        raw = pickle.load(f)
    R = (raw != 0).astype(np.float32).tocsr()
    n_u, n_i = R.shape
    a = sp.csr_matrix((n_u, n_u), dtype=np.float32)
    b = sp.csr_matrix((n_i, n_i), dtype=np.float32)
    mat = sp.vstack([sp.hstack([a, R]), sp.hstack([R.T, b])], format="csr")
    mat = (mat != 0).astype(np.float32)
    mat = (mat + sp.eye(mat.shape[0], format="csr", dtype=np.float32)).tocsr()

    deg = np.asarray(mat.sum(axis=-1)).ravel()
    d_inv_sqrt = np.zeros_like(deg, dtype=np.float32)
    nz = deg > 0
    d_inv_sqrt[nz] = np.power(deg[nz], -0.5)
    d_mat = sp.diags(d_inv_sqrt)
    res = (d_mat @ mat @ d_mat).tocsr().astype(np.float32)
    res.sort_indices()
    return res


def load_aug_adj_npz(aug_adj_path: str) -> sp.csr_matrix:
    """加载 DataHandler.py 缓存的高阶增强图 closure_adj_l*_topk100.npz"""
    mat = sp.load_npz(aug_adj_path).tocsr().astype(np.float32)
    mat.sort_indices()
    return mat


def resolve_submodule_prefix_and_layers(
    model_obj: Optional[torch.nn.Module],
    sd: Dict[str, torch.Tensor],
    stage: str,
    cli_gnn_layer: Optional[int],
) -> Tuple[str, int]:
    """根据 stage 精确锁定子模块前缀，避免 Stage 2 误取 teacher.* 权重"""
    if stage == "teacher":
        prefix = "teacher." if "teacher.uEmbeds" in sd else ""
        submod = getattr(model_obj, "teacher", model_obj) if model_obj is not None else None
    elif stage == "mid_teacher":
        prefix = "middle_teacher." if "middle_teacher.uEmbeds" in sd else ""
        submod = getattr(model_obj, "middle_teacher", model_obj) if model_obj is not None else None
    else:  # student
        prefix = "student." if "student.uEmbeds" in sd else ""
        submod = getattr(model_obj, "student", model_obj) if model_obj is not None else None

    detected_layers = None
    if submod is not None:
        if hasattr(submod, "net_layer"):
            detected_layers = len(submod.net_layer)
        elif hasattr(submod, "gcnLayers"):
            detected_layers = len(submod.gcnLayers)
        elif hasattr(submod, "layer_num"):
            detected_layers = int(submod.layer_num)

    if detected_layers is not None and cli_gnn_layer is not None and detected_layers != cli_gnn_layer:
        print(f"[Warn] 命令行 --gnn-layer={cli_gnn_layer} 与 checkpoint 实际层数 {detected_layers} 不一致，自动采用实际层数 {detected_layers}！")
        gnn_layer = detected_layers
    else:
        gnn_layer = detected_layers if detected_layers is not None else (cli_gnn_layer or 2)

    return prefix, gnn_layer


def pack_dense_to_compact_csr(mat: np.ndarray, val_dtype: np.dtype) -> Dict[str, np.ndarray]:
    csr = sp.csr_matrix(mat)
    csr.eliminate_zeros()
    csr.sort_indices()
    n_rows, n_cols = csr.shape
    col_dtype = np.uint8 if n_cols <= 255 else np.uint16
    ptr_dtype = np.int32 if csr.nnz < 2**31 - 1 else np.int64
    return {
        "shape": np.array([n_rows, n_cols], dtype=np.int32),
        "indptr": csr.indptr.astype(ptr_dtype),
        "indices": csr.indices.astype(col_dtype),
        "data": csr.data.astype(val_dtype),
    }


def unpack_compact_csr_to_dense(
    shape: Tuple[int, int],
    indptr: np.ndarray,
    indices: np.ndarray,
    data: np.ndarray,
    out_dtype: np.dtype = np.float32,
) -> np.ndarray:
    n_rows, n_cols = int(shape[0]), int(shape[1])
    out = np.zeros((n_rows, n_cols), dtype=out_dtype)
    counts = np.diff(indptr)
    rows = np.repeat(np.arange(n_rows, dtype=np.int32), counts)
    out[rows, indices.astype(np.int32)] = data.astype(out_dtype)
    return out


def pack_adj_to_compact_csr(adj_csr: sp.csr_matrix, val_dtype: np.dtype) -> Dict[str, np.ndarray]:
    adj_csr.eliminate_zeros()
    adj_csr.sort_indices()
    ptr_dtype = np.int32 if adj_csr.nnz < 2**31 - 1 else np.int64
    return {
        "shape": np.array(adj_csr.shape, dtype=np.int32),
        "indptr": adj_csr.indptr.astype(ptr_dtype),
        "indices": adj_csr.indices.astype(np.int32),
        "data": adj_csr.data.astype(val_dtype),
    }


def quantize_per_row_int8(mat: np.ndarray) -> Tuple[np.ndarray, np.ndarray]:
    max_abs = np.max(np.abs(mat), axis=1, keepdims=True)
    scales = np.where(max_abs > 1e-8, max_abs / 127.0, 1.0).astype(np.float16)
    q = np.clip(np.round(mat / scales.astype(np.float32)), -127, 127).astype(np.int8)
    return q, scales.ravel()


def sparse_propagate_scipy(
    u_emb: np.ndarray,
    i_emb: np.ndarray,
    adj_csr: sp.csr_matrix,
    n_layers: int,
    residual: bool = False,
    agg: str = "sum",
    bipartite_half: bool = False,
) -> Tuple[np.ndarray, np.ndarray]:
    """严格对齐 Model.py::LightGCN / LightGCN_sp 的 L 层传播逻辑（默认 residual=False, agg='sum'）"""
    n_u = u_emb.shape[0]
    e = np.vstack([u_emb, i_emb]).astype(np.float32)
    acc = e.copy()
    for _ in range(n_layers):
        ne = adj_csr.dot(e)
        if residual:
            ne = ne + e
        e = ne
        acc += e
    if agg == "mean":
        acc /= (n_layers + 1)
    return acc[:n_u], acc[n_u:]


def verify_export_parity(
    npz_path: str,
    ref_u_final: np.ndarray,
    ref_i_final: np.ndarray,
    n_layers: int,
    residual: bool,
    agg: str,
    sample_users: int = 200,
) -> Dict[str, float]:
    pack = np.load(npz_path)
    n_u = int(pack["n_users"])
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
    rec_u, rec_i = sparse_propagate_scipy(
        all_emb[:n_u], all_emb[n_u:], adj_csr,
        n_layers=n_layers, residual=residual, agg=agg,
    )

    rng = np.random.default_rng(42)
    uids = rng.choice(n_u, size=min(sample_users, n_u), replace=False)
    ref_scores = ref_u_final[uids] @ ref_i_final.T
    rec_scores = rec_u[uids] @ rec_i.T

    jaccards = []
    for k in range(len(uids)):
        t_ref = set(np.argpartition(ref_scores[k], -20)[-20:].tolist())
        t_rec = set(np.argpartition(rec_scores[k], -20)[-20:].tolist())
        jaccards.append(len(t_ref & t_rec) / len(t_ref | t_rec))

    cos_u = float(
        np.mean(
            np.sum(ref_u_final[uids] * rec_u[uids], axis=1)
            / (np.linalg.norm(ref_u_final[uids], axis=1) * np.linalg.norm(rec_u[uids], axis=1) + 1e-12)
        )
    )
    return {
        "max_abs_diff_u": float(np.max(np.abs(rec_u - ref_u_final))),
        "max_abs_diff_i": float(np.max(np.abs(rec_i - ref_i_final))),
        "mean_cosine_u": cos_u,
        "top20_jaccard": float(np.mean(jaccards)),
    }


def main() -> None:
    parser = argparse.ArgumentParser(description="LightGNN 紧凑稀疏导出工具（ML-20M 精确对齐版）")
    parser.add_argument("--ckpt", type=str, required=True, help="待导出的 .mod 文件路径")
    parser.add_argument("--inspect", action="store_true", help="仅探测 .mod 内部结构并退出")
    parser.add_argument("--trn-mat", type=str, default=None, help="trnMat.pkl 路径（Stage 1/3 必填）")
    parser.add_argument("--aug-adj", type=str, default=None, help="closure_adj_*.npz 路径（Stage 2 mid_teacher 必填）")
    parser.add_argument("--out-dir", type=str, default="./exported_models", help="导出根目录")
    parser.add_argument("--name", type=str, default="lightgnn_model", help="模型导出子目录名")
    parser.add_argument("--stage", type=str, default="student", choices=["teacher", "mid_teacher", "student"])
    parser.add_argument("--gnn-layer", type=int, default=None, help="图卷积层数（留空则自动从 checkpoint 读取）")
    parser.add_argument("--residual", action="store_true", help="是否额外加残差（本仓库 LightGCN/LightGCN_sp 请勿开启）")
    parser.add_argument("--agg", type=str, default="sum", choices=["sum", "mean"], help="多层聚合方式（本仓库为 sum）")
    parser.add_argument("--dtype", type=str, default="both", choices=["fp32", "fp16", "both"])
    parser.add_argument("--compress", action="store_true", help="启用 zip 压缩 (np.savez_compressed)")
    parser.add_argument("--export-mobile", action="store_true", help="额外导出手机端侧物品表（稀疏FP16 + INT8）")
    parser.add_argument("--verify", action="store_true", help="导出后重载并校验数值与 Top-20 一致性")
    args = parser.parse_args()

    if os.getcwd() not in sys.path:
        sys.path.insert(0, os.getcwd())

    if args.inspect:
        inspect_checkpoint(args.ckpt)
        return

    out_dir = Path(args.out_dir) / args.name
    out_dir.mkdir(parents=True, exist_ok=True)
    raw_size_mb = os.path.getsize(args.ckpt) / (1024 ** 2)

    ckpt = safe_torch_load(args.ckpt, map_location="cpu")
    model_obj = ckpt["model"] if isinstance(ckpt, dict) and isinstance(ckpt.get("model"), torch.nn.Module) else (
        ckpt if isinstance(ckpt, torch.nn.Module) else None
    )
    sd = model_obj.state_dict() if model_obj is not None else (ckpt["model"] if isinstance(ckpt, dict) and "model" in ckpt else ckpt)

    prefix, gnn_layer = resolve_submodule_prefix_and_layers(model_obj, sd, args.stage, args.gnn_layer)
    print(f"[{args.name}] stage={args.stage}, prefix='{prefix}', gnn_layer={gnn_layer}")

    # 1. 提取嵌入并按 Model.py::LightGCN_sp.forward 应用 emb_mask2_fixed
    u_emb = sd[f"{prefix}uEmbeds"].detach().cpu().float().numpy()
    i_emb = sd[f"{prefix}iEmbeds"].detach().cpu().float().numpy()
    all_emb = np.vstack([u_emb, i_emb])
    if f"{prefix}emb_mask2_fixed" in sd:
        emb_mask = sd[f"{prefix}emb_mask2_fixed"].detach().cpu().float().numpy()
        all_emb = all_emb * emb_mask
    n_u, dim = u_emb.shape
    n_i = i_emb.shape[0]
    u_emb, i_emb = all_emb[:n_u], all_emb[n_u:]

    # 2. 构建基础稀疏图拓扑并校验 csr_val 严格一致
    if args.stage == "mid_teacher":
        if not args.aug_adj:
            raise ValueError("导出 Stage 2 mid_teacher 必须传入 --aug-adj 指向 Datasets/sparse_ml20m/closure_adj_*.npz")
        base_csr = load_aug_adj_npz(args.aug_adj)
    else:
        if not args.trn_mat:
            raise ValueError("导出 Stage 1/3 必须传入 --trn-mat 指向 Datasets/sparse_ml20m/trnMat.pkl")
        base_csr = load_base_adj_with_self_loop(args.trn_mat)

    orig_edges = int(base_csr.nnz)
    eff_data = base_csr.data.astype(np.float32).copy()

    # 若 checkpoint 保存了 csr_val，校验边数与数值完全对齐，再按 Model.py 公式乘边权与掩码
    if f"{prefix}csr_val" in sd:
        csr_val = sd[f"{prefix}csr_val"].detach().cpu().float().numpy()
        if csr_val.size != eff_data.size:
            raise ValueError(f"图边数不匹配！基础图 nnz={eff_data.size:,} vs checkpoint csr_val={csr_val.size:,}")
        max_val_err = float(np.max(np.abs(eff_data - csr_val)))
        if max_val_err > 1e-4:
            print(f"[Warn] 重建图边权与 csr_val 最大差值为 {max_val_err:.2e}，将直接使用 checkpoint 的 csr_val。")
        else:
            print(f"[OK] 基础图 CSR 边序与 checkpoint csr_val 严格对齐 (max_err={max_val_err:.2e})")
        eff_data = csr_val.copy()

    if f"{prefix}adj_mask1_train" in sd:
        eff_data *= sd[f"{prefix}adj_mask1_train"].detach().cpu().float().numpy()
    if args.stage == "student" and f"{prefix}adj_mask2_fixed" in sd:
        eff_data *= sd[f"{prefix}adj_mask2_fixed"].detach().cpu().float().numpy()

    # 物理剔除 0 边
    adj_csr = sp.csr_matrix((eff_data, base_csr.indices.copy(), base_csr.indptr.copy()), shape=base_csr.shape, dtype=np.float32)
    adj_csr.data[np.abs(adj_csr.data) <= 1e-12] = 0.0
    adj_csr.eliminate_zeros()
    adj_csr.sort_indices()

    emb_nnz = int(np.count_nonzero(all_emb))
    emb_ratio = emb_nnz / all_emb.size
    edge_ratio = adj_csr.nnz / orig_edges
    print(
        f"  Users={n_u:,}, Items={n_i:,}, Dim={dim}, Layers={gnn_layer}\n"
        f"  Embedding NNZ: {emb_nnz:,} / {all_emb.size:,} ({emb_ratio*100:.2f}%)\n"
        f"  Graph Edges  : {adj_csr.nnz:,} / {orig_edges:,} ({edge_ratio*100:.2f}%)"
    )

    ref_u_final, ref_i_final = None, None
    if args.verify or args.export_mobile:
        ref_u_final, ref_i_final = sparse_propagate_scipy(
            u_emb, i_emb, adj_csr, n_layers=gnn_layer, residual=args.residual, agg=args.agg
        )

    save_fn = np.savez_compressed if args.compress else np.savez
    dtypes_to_export = ["fp32", "fp16"] if args.dtype == "both" else [args.dtype]
    exported_files: Dict[str, Any] = {}

    for dt_name in dtypes_to_export:
        np_dt = np.float32 if dt_name == "fp32" else np.float16
        emb_pack = pack_dense_to_compact_csr(all_emb, val_dtype=np_dt)
        adj_pack = pack_adj_to_compact_csr(adj_csr, val_dtype=np_dt)

        npz_path = out_dir / f"model_{dt_name}.npz"
        save_fn(
            npz_path,
            n_users=np.int32(n_u),
            n_items=np.int32(n_i),
            dim=np.int32(dim),
            gnn_layer=np.int32(gnn_layer),
            residual=np.bool_(args.residual),
            bipartite_half=np.bool_(False),
            emb_shape=emb_pack["shape"],
            emb_indptr=emb_pack["indptr"],
            emb_indices=emb_pack["indices"],
            emb_data=emb_pack["data"],
            adj_shape=adj_pack["shape"],
            adj_indptr=adj_pack["indptr"],
            adj_indices=adj_pack["indices"],
            adj_data=adj_pack["data"],
        )
        size_mb = os.path.getsize(npz_path) / (1024 ** 2)
        info = {
            "file": str(npz_path.name),
            "size_mb": round(size_mb, 3),
            "emb_bytes_mb": round((emb_pack["indptr"].nbytes + emb_pack["indices"].nbytes + emb_pack["data"].nbytes) / 1024**2, 3),
            "adj_bytes_mb": round((adj_pack["indptr"].nbytes + adj_pack["indices"].nbytes + adj_pack["data"].nbytes) / 1024**2, 3),
            "bipartite_half": False,
        }
        if args.verify and ref_u_final is not None:
            parity = verify_export_parity(str(npz_path), ref_u_final, ref_i_final, gnn_layer, args.residual, args.agg)
            info["parity"] = parity
            print(
                f"  -> {npz_path.name}: {size_mb:.2f} MB (emb={info['emb_bytes_mb']:.2f}, adj={info['adj_bytes_mb']:.2f}) | "
                f"Top20 Jaccard={parity['top20_jaccard']:.4f}, cos={parity['mean_cosine_u']:.6f}"
            )
        else:
            print(f"  -> {npz_path.name}: {size_mb:.2f} MB (emb={info['emb_bytes_mb']:.2f}, adj={info['adj_bytes_mb']:.2f})")
        exported_files[dt_name] = info

    mobile_info = None
    if args.export_mobile and ref_i_final is not None:
        item_init_csr = pack_dense_to_compact_csr(i_emb, val_dtype=np.float16)
        item_final_int8, item_final_scales = quantize_per_row_int8(ref_i_final)

        mob_sparse_path = out_dir / "mobile_item_init_sparse_fp16.npz"
        save_fn(
            mob_sparse_path,
            n_items=np.int32(n_i), dim=np.int32(dim),
            shape=item_init_csr["shape"], indptr=item_init_csr["indptr"],
            indices=item_init_csr["indices"], data=item_init_csr["data"],
        )
        mob_int8_path = out_dir / "mobile_item_final_int8.npz"
        save_fn(
            mob_int8_path,
            n_items=np.int32(n_i), dim=np.int32(dim),
            item_q=item_final_int8, item_scales=item_final_scales,
        )
        mobile_info = {
            "item_init_sparse_fp16_mb": round(os.path.getsize(mob_sparse_path) / 1024**2, 3),
            "item_final_dense_int8_mb": round(os.path.getsize(mob_int8_path) / 1024**2, 3),
        }
        print(f"  -> Mobile: init_sparse_fp16={mobile_info['item_init_sparse_fp16_mb']:.2f} MB, final_dense_int8={mobile_info['item_final_dense_int8_mb']:.2f} MB")

    meta = {
        "name": args.name,
        "stage": args.stage,
        "source_ckpt": os.path.abspath(args.ckpt),
        "raw_ckpt_mb": round(raw_size_mb, 3),
        "n_users": n_u,
        "n_items": n_i,
        "dim": dim,
        "gnn_layer": gnn_layer,
        "residual": args.residual,
        "agg": args.agg,
        "emb_nnz": emb_nnz,
        "emb_preserve_ratio": round(emb_ratio, 6),
        "edge_nnz": int(adj_csr.nnz),
        "orig_edges": orig_edges,
        "edge_preserve_ratio": round(edge_ratio, 6),
        "exports": exported_files,
        "mobile": mobile_info,
    }
    with open(out_dir / "meta.json", "w", encoding="utf-8") as f:
        json.dump(meta, f, indent=2, ensure_ascii=False)


if __name__ == "__main__":
    main()