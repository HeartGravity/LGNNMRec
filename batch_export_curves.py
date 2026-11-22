"""
LightGNN v1_no_ureg 与 v2_full_lightgnn 全套 PRN 1-12 批量导出及曲线数据汇总脚本
用法示例：
  python batch_export_curves.py \
    --trn-mat ./Datasets/ml20m/trnMat.pkl \
    --teacher-ckpt ./outModels/ml20m/stage1_teacher/teacher_l6_d128.mod \
    --mid-ckpt ./outModels/ml20m/stage2_mid_teacher/mid_teacher_l4_d128_aug.mod \
    --v1-dir ./outModels/ml20m/stage3_student/v1_no_ureg \
    --v2-dir ./outModels/ml20m/stage3_student/v2_full_lightgnn \
    --v1-csv ./stage3_agg_summary.csv \
    --v2-csv ./stage3_agg_v2_summary.csv \
    --out-root ./exported_models_curve \
    --online-root ./exported_models_online
"""

import argparse
import csv
import json
import os
import re
import subprocess
import sys
from pathlib import Path
from typing import Dict, List, Optional, Tuple

# PRN 1..12 与原仓库文件后缀 (Adj_int, Emb_int) 的标准映射（对应你的 summary CSV）
PRN_SUFFIX_MAP: Dict[int, str] = {
    1: "100_100",
    2: "84_79",
    3: "72_63",
    4: "61_51",
    5: "52_40",
    6: "44_32",
    7: "37_26",
    8: "32_20",
    9: "27_16",
    10: "23_13",
    11: "19_10",
    12: "16_8",
}

# 推荐挂载到线上展示与端侧测试的核心模型集合
ONLINE_CORE_MODELS = {
    "00_teacher_l6",
    "01_mid_teacher_l4",
    "v2_prn05",
    "v2_prn10",
    "v2_prn11",
    "v2_prn12",
    # "v1_prn11",  # 消融对照：同为 PRN 11，直观对比有无均匀性正则
}


def find_prn_ckpt(folder: Path, prn: int) -> Optional[Path]:
    """在指定目录内匹配对应 PRN 档位的 .mod 文件（兼容 prnXX 与 adj_emb 两种命名）"""
    if not folder or not folder.exists():
        return None
    suffix = PRN_SUFFIX_MAP[prn]
    candidates = sorted(folder.glob("*.mod"))

    # 1. 优先匹配显式 prn01 / prn1 / prn_01
    pat_prn = re.compile(rf"(?:^|[^0-9a-zA-Z])prn[_-]?0?{prn}(?:[^0-9]|$)", re.IGNORECASE)
    for p in candidates:
        if pat_prn.search(p.stem):
            return p

    # 2. 回退匹配原仓库按保留率生成的后缀，如 *_19_10.mod
    pat_ratio = re.compile(rf"(?:^|_){suffix}(?:$|_)")
    for p in candidates:
        if pat_ratio.search(p.stem):
            return p

    return None


def run_export_one(
    ckpt: Path,
    trn_mat: str,
    out_root: Path,
    name: str,
    stage: str,
    gnn_layer: int,
    dtype: str,
    export_mobile: bool,
    verify: bool,
    residual: bool,
    bipartite_half: bool,
    skip_existing: bool,
    extra_args: List[str],
    aug_adj: Optional[str] = None,
) -> bool:
    """调用 export_sparse.py 导出单个检查点"""
    target_meta = out_root / name / "meta.json"
    if skip_existing and target_meta.exists():
        print(f"[Skip] {name} 已存在 ({target_meta})")
        return True

    cmd = [
        sys.executable,
        "export_sparse.py",
        "--ckpt", str(ckpt),
        "--trn-mat", trn_mat,
        "--out-dir", str(out_root),
        "--name", name,
        "--stage", stage,
        "--gnn-layer", str(gnn_layer),
        "--dtype", dtype,
    ]
    if stage == "mid_teacher" and aug_adj:
        cmd.extend(["--aug-adj", aug_adj])
    else:
        cmd.extend(["--trn_mat", trn_mat])

    if export_mobile:
        cmd.append("--export-mobile")
    if verify:
        cmd.append("--verify")
    if residual:
        cmd.append("--residual")
    if bipartite_half:
        cmd.append("--bipartite-half")
    cmd.extend(extra_args)

    print(f"\n>>> Exporting [{name}] from {ckpt.name}")
    res = subprocess.run(cmd)
    if res.returncode != 0:
        print(f"[Error] 导出失败: {name} (exit={res.returncode})")
        return False
    return True


def load_summary_csv(csv_path: Optional[str]) -> Dict[int, Dict[str, float]]:
    """读取 stage3_agg*_summary.csv 中的离线评测指标"""
    out: Dict[int, Dict[str, float]] = {}
    if not csv_path or not os.path.exists(csv_path):
        return out
    with open(csv_path, "r", encoding="utf-8") as f:
        reader = csv.DictReader(f)
        for row in reader:
            prn = int(row["PRN"])
            out[prn] = {
                "csv_adj_pct": float(row["Adj_Pct"].rstrip("%")),
                "csv_emb_pct": float(row["Emb_Pct"].rstrip("%")),
                "recall20": float(row["Recall@20"]),
                "ndcg20": float(row["NDCG@20"]),
                "vs_teacher_pct": float(row["vs_Teacher_Pct"]),
                "vs_mid_teacher_pct": float(row["vs_MidTea_Pct"]),
            }
    return out


def build_pareto_json(
    out_root: Path,
    v1_csv: Optional[str],
    v2_csv: Optional[str],
    teacher_recall: float,
    mid_recall: float,
) -> None:
    """整合所有导出模型的 meta.json + 离线评估 CSV，生成前端 ECharts 直读 JSON"""
    v1_metrics = load_summary_csv(v1_csv)
    v2_metrics = load_summary_csv(v2_csv)

    def _read_meta(name: str) -> Optional[dict]:
        p = out_root / name / "meta.json"
        if not p.exists():
            return None
        with open(p, "r", encoding="utf-8") as f:
            return json.load(f)

    def _pack_series(prefix: str, metrics_map: Dict[int, Dict[str, float]]) -> List[dict]:
        rows = []
        for prn in range(1, 13):
            name = f"{prefix}_prn{prn:02d}"
            meta = _read_meta(name)
            m = metrics_map.get(prn, {})
            if meta is None and not m:
                continue
            item = {"prn": prn, "model_name": name, **m}
            if meta is not None:
                exports = meta.get("exports", {})
                item.update({
                    "actual_emb_ratio_pct": round(meta["emb_preserve_ratio"] * 100.0, 2),
                    "actual_edge_ratio_pct": round(meta["edge_preserve_ratio"] * 100.0, 2),
                    "raw_ckpt_mb": meta["raw_ckpt_mb"],
                    "fp32_mb": exports.get("fp32", {}).get("size_mb"),
                    "fp16_mb": exports.get("fp16", {}).get("size_mb"),
                    "mobile": meta.get("mobile"),
                })
            rows.append(item)
        return rows

    payload = {
        "baselines": {
            "teacher": {
                "name": "00_teacher_l6",
                "recall20": teacher_recall,
                "meta": _read_meta("00_teacher_l6"),
            },
            "mid_teacher": {
                "name": "01_mid_teacher_l4",
                "recall20": mid_recall,
                "meta": _read_meta("01_mid_teacher_l4"),
            },
        },
        "v1_no_ureg": _pack_series("v1", v1_metrics),
        "v2_full_lightgnn": _pack_series("v2", v2_metrics),
    }
    save_path = out_root / "pareto_curve_data.json"
    with open(save_path, "w", encoding="utf-8") as f:
        json.dump(payload, f, indent=2, ensure_ascii=False)
    print(f"\n[Done] 前端帕累托曲线汇总数据已写入: {save_path}")


def link_online_models(out_root: Path, online_root: Path) -> None:
    """将线上展示精选模型以软链接方式挂载到 online_root，零额外磁盘占用"""
    online_root.mkdir(parents=True, exist_ok=True)
    for name in sorted(ONLINE_CORE_MODELS):
        src = (out_root / name).resolve()
        dst = online_root / name
        if not src.exists():
            continue
        if dst.is_symlink() or dst.exists():
            dst.unlink()
        os.symlink(src, dst)
        print(f"  [Online Link] {dst} -> {src}")


def main() -> None:
    parser = argparse.ArgumentParser(description="批量导出 LightGNN v1/v2 全套 PRN 曲线模型")
    parser.add_argument("--trn-mat", type=str, required=True, help="trnMat.pkl 路径")
    parser.add_argument("--teacher-ckpt", type=str, default=None, help="Stage 1 Teacher .mod 路径")
    parser.add_argument("--mid-ckpt", type=str, default=None, help="Stage 2 Mid-Teacher .mod 路径")
    parser.add_argument("--v1-dir", type=str, required=True, help="v1_no_ureg 目录")
    parser.add_argument("--v2-dir", type=str, required=True, help="v2_full_lightgnn 目录")
    parser.add_argument("--v1-csv", type=str, default=None, help="stage3_agg_summary.csv 路径")
    parser.add_argument("--v2-csv", type=str, default=None, help="stage3_agg_v2_summary.csv 路径")
    parser.add_argument("--out-root", type=str, default="./exported_models_curve", help="全套曲线模型导出根目录")
    parser.add_argument("--online-root", type=str, default="./exported_models_online", help="线上精选模型软链接目录")
    parser.add_argument("--dtype", type=str, default="both", choices=["fp32", "fp16", "both"])
    parser.add_argument("--residual", action="store_true", help="透传 --residual 给 export_sparse.py")
    parser.add_argument("--bipartite-half", action="store_true", help="透传 --bipartite-half")
    parser.add_argument("--verify-core-only", action="store_true", default=True, help="仅对核心模型跑 --verify 节省时间")
    parser.add_argument("--verify-all", action="store_true", help="所有 26 个模型均运行 --verify")
    parser.add_argument("--skip-existing", action="store_true", help="跳过已导出的模型（断点续跑）")
    parser.add_argument("--teacher-recall", type=float, default=0.1396)
    parser.add_argument("--mid-recall", type=float, default=0.1473)
    # 若 --inspect 发现自定义键名，可一次性透传给所有导出任务
    parser.add_argument("--u-key", type=str, default=None)
    parser.add_argument("--i-key", type=str, default=None)
    parser.add_argument("--weight-key", type=str, default=None)
    parser.add_argument("--mask-key", type=str, default=None)
    parser.add_argument("--mid-adj", type=str, default=None, help="Stage 2 增强图closure_adj_*.npz路径")
    args = parser.parse_args()

    out_root = Path(args.out_root)
    out_root.mkdir(parents=True, exist_ok=True)

    extra_args: List[str] = []
    for flag, val in [
        ("--u-key", args.u_key),
        ("--i-key", args.i_key),
        ("--weight-key", args.weight_key),
        ("--mask-key", args.mask_key),
    ]:
        if val:
            extra_args.extend([flag, val])

    tasks: List[Tuple[str, Path, str, int]] = []
    if args.teacher_ckpt:
        tasks.append(("00_teacher_l6", Path(args.teacher_ckpt), "teacher", 6))
    if args.mid_ckpt:
        tasks.append(("01_mid_teacher_l4", Path(args.mid_ckpt), "mid_teacher", 4))

    for prefix, folder in [("v1", Path(args.v1_dir)), ("v2", Path(args.v2_dir))]:
        for prn in range(1, 13):
            ckpt = find_prn_ckpt(folder, prn)
            if ckpt is None:
                print(f"[Warn] 未在 {folder} 中找到 PRN {prn:02d} (后缀 {PRN_SUFFIX_MAP[prn]}) 对应的 .mod，已跳过")
                continue
            tasks.append((f"{prefix}_prn{prn:02d}", ckpt, "student", 2))

    print(f"共匹配到 {len(tasks)} 个检查点，开始批量导出至 {out_root} ...")
    for name, ckpt, stage, layer in tasks:
        is_core = name in ONLINE_CORE_MODELS
        run_export_one(
            ckpt=ckpt,
            trn_mat=args.trn_mat,
            out_root=out_root,
            name=name,
            stage=stage,
            gnn_layer=layer,
            dtype=args.dtype,
            export_mobile=is_core,  # 仅对线上/端侧核心模型生成手机端资产，节省磁盘
            verify=(args.verify_all or is_core),
            residual=args.residual,
            bipartite_half=args.bipartite_half,
            skip_existing=args.skip_existing,
            extra_args=extra_args,
        )

    build_pareto_json(out_root, args.v1_csv, args.v2_csv, args.teacher_recall, args.mid_recall)
    print("\n正在挂载线上精选核心模型目录...")
    link_online_models(out_root, Path(args.online_root))


if __name__ == "__main__":
    main()