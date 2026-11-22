"""
读取并对比 LightGNN Stage 3（以及 Stage 1/2）生成的 .his 文件与训练日志。
特性：
  1. 安全反序列化包含 CUDA Tensor 的 .his 文件（GPU/CPU 环境通用）。
  2. 自动按 PRN 轮次切分累积的 self.metrics，还原各稀疏度（100_100 -> 16_8）各自的真实指标。
  3. 可选结合训练日志（--log）补全最后一轮（如 16_8）因 saveHistory 时序滞后未写入的峰值。
  4. 支持导出 CSV（--csv）、绘制稀疏度-精度曲线图（--plot）以及查看逐 Epoch 明细（--detail）。
"""

import argparse
import csv
import io
import os
import pickle
import re
from pathlib import Path

try:
    import torch
except ImportError:
    torch = None


class CPUUnpickler(pickle.Unpickler):
    """兼容在 CPU 环境或不同 GPU 编号下加载含 CUDA Tensor 的 .his 文件。"""
    def find_class(self, module, name):
        if module == "torch.storage" and name == "_load_from_bytes" and torch is not None:
            return lambda b: torch.load(io.BytesIO(b), map_location="cpu", weights_only=False)
        return super().find_class(module, name)


def load_his(path: Path) -> dict:
    with open(path, "rb") as f:
        raw = CPUUnpickler(f).load()
    cleaned = {}
    for k, seq in raw.items():
        vals = []
        for v in seq:
            vals.append(float(v.item()) if hasattr(v, "item") else float(v))
        cleaned[k] = vals
    return cleaned


def parse_sparsity_from_name(name: str):
    """从文件名提取类型与 (adj_spar, emb_spar)，例如 fnl_stu_his_2nd_best_w_edge_wei_84_79.his。"""
    m = re.search(r"_(best_global|best_w_edge_wei|2nd_best_w_edge_wei|best_wo_edge_wei|2nd_best_wo_edge_wei)_(\d+)_(\d+)\.his$", name)
    if m:
        return m.group(1), int(m.group(2)), int(m.group(3))
    return "single", None, None


def parse_log_file(log_path: Path) -> dict:
    """从 Stage 3 训练日志提取每个 PRN 的精确最优指标与真实浮点稀疏度。"""
    pattern = re.compile(
        r"PRN:\[(\d+)\].*?Epoch:\[(\d+)/(\d+)\],\s*"
        r"Recall:\[([0-9.]+)\]\s*NDCG:\[([0-9.]+)\]\s*\|\s*"
        r"Best Recall:\[([0-9.]+)\]\s*Best NDCG:\[([0-9.]+)\]\s*at Epoch:\[(\d+)\]\s*\|\s*"
        r"Adj:\[([0-9.]+)%\]\s*Emb:\[([0-9.]+)%\]"
    )
    end_test_pat = re.compile(r"Epoch\s+(\d+)/(\d+),\s*Test:\s*Recall\s*=\s*([0-9.]+),\s*NDCG\s*=\s*([0-9.]+)")

    prn_info = {}
    cur_prn = None
    with open(log_path, "r", encoding="utf-8", errors="ignore") as f:
        for line in f:
            m = pattern.search(line)
            if m:
                prn = int(m.group(1))
                cur_prn = prn
                prn_info[prn] = {
                    "prn": prn,
                    "mask_epoch": int(m.group(3)),
                    "best_recall": float(m.group(6)),
                    "best_ndcg": float(m.group(7)),
                    "best_ep": int(m.group(8)),
                    "adj_exact": float(m.group(9)),
                    "emb_exact": float(m.group(10)),
                }
                continue
            m_end = end_test_pat.search(line)
            if m_end and cur_prn is not None and int(m_end.group(1)) == int(m_end.group(2)):
                prn_info[cur_prn]["end_recall"] = float(m_end.group(3))
                prn_info[cur_prn]["end_ndcg"] = float(m_end.group(4))
    return prn_info


def inspect_single_file(his_path: Path, tst_epoch: int):
    data = load_his(his_path)
    tr_loss = data.get("TrainLoss", [])
    tr_pre = data.get("TrainpreLoss", [])
    te_rec = data.get("TestRecall", [])
    te_ndcg = data.get("TestNDCG", [])

    print(f"=== Single File: {his_path} ===")
    print(f"Train points: {len(tr_loss)} | Test points: {len(te_rec)}")
    print(f"{'Eval#':>5} | {'Epoch':>5} | {'TrainLoss':>10} | {'PreLoss':>10} | {'TestRecall':>10} | {'TestNDCG':>10}")
    print("-" * 66)
    n = max(len(tr_loss), len(te_rec))
    for i in range(n):
        ep = i * tst_epoch
        l_str = f"{tr_loss[i]:.5f}" if i < len(tr_loss) else "-"
        p_str = f"{tr_pre[i]:.5f}" if i < len(tr_pre) else "-"
        r_str = f"{te_rec[i]:.5f}" if i < len(te_rec) else "(pending)"
        n_str = f"{te_ndcg[i]:.5f}" if i < len(te_ndcg) else "(pending)"
        print(f"{i:>5} | {ep:>5} | {l_str:>10} | {p_str:>10} | {r_str:>10} | {n_str:>10}")
    if te_rec:
        best_idx = max(range(len(te_rec)), key=lambda i: te_rec[i])
        print("-" * 66)
        print(f"Max recorded TestRecall = {te_rec[best_idx]:.5f}, TestNDCG = {te_ndcg[best_idx]:.5f} (Eval #{best_idx}, Epoch {best_idx * tst_epoch})")


def analyze_stage3_dir(args):
    his_dir = Path(args.his_dir)
    all_files = sorted(his_dir.glob("*.his"))
    if not all_files:
        raise FileNotFoundError(f"在目录 {his_dir} 下未找到任何 .his 文件。")

    # 优先选取 _2nd_best_w_edge_wei_ 系列（包含全部稀疏度节点）
    selected = []
    for p in all_files:
        tag, adj_s, emb_s = parse_sparsity_from_name(p.name)
        if tag == args.series and adj_s is not None:
            selected.append((adj_s, emb_s, p))

    if not selected:
        # 回退：按 (adj, emb) 去重选取全部可解析文件
        seen = {}
        for p in all_files:
            tag, adj_s, emb_s = parse_sparsity_from_name(p.name)
            if adj_s is not None and (adj_s, emb_s) not in seen:
                seen[(adj_s, emb_s)] = p
        selected = [(a, e, p) for (a, e), p in seen.items()]

    # 按保留率从高到低排序（PRN 1 -> PRN N）
    selected.sort(key=lambda x: (-x[0], -x[1]))

    # 加载全部 .his，并以最完整的一份作为全局时间轴
    loaded = [(adj_s, emb_s, p, load_his(p)) for adj_s, emb_s, p in selected]
    full_his = max(loaded, key=lambda x: len(x[3].get("TrainLoss", [])))[3]

    ep_list = [int(x.strip()) for x in args.epoch_list.split(",")] if args.epoch_list else None
    log_info = parse_log_file(Path(args.log)) if args.log else {}

    rows = []
    full_tr_loss = full_his.get("TrainLoss", [])
    full_tr_pre = full_his.get("TrainpreLoss", [])
    full_te_rec = full_his.get("TestRecall", [])
    full_te_ndcg = full_his.get("TestNDCG", [])

    tr_cursor, te_cursor = 0, 0
    for idx, (adj_s, emb_s, path, hdata) in enumerate(loaded):
        prn = idx + 1
        if prn == args.esc_train_prn_run:
            cur_ep = 1
            n_tr = 0
            n_te = 2
        else:
            if ep_list is not None:
                cur_ep = ep_list[prn] if ep_list[0] == 0 else ep_list[idx]
            elif prn in log_info:
                cur_ep = log_info[prn]["mask_epoch"]
            else:
                cur_ep = args.mask_epoch
            n_tr = (cur_ep - 1) // args.tst_epoch + 1
            n_te = n_tr + 1

        tr_start, tr_end = tr_cursor, min(tr_cursor + n_tr, len(full_tr_loss))
        te_start, te_end = te_cursor, min(te_cursor + n_te, len(full_te_rec))
        tr_cursor += n_tr
        te_cursor += n_te

        tr_slice = full_tr_loss[tr_start:tr_end]
        pre_slice = full_tr_pre[tr_start:tr_end]
        rec_slice = full_te_rec[te_start:te_end]
        ndcg_slice = full_te_ndcg[te_start:te_end]

        cur_tr_len = len(hdata.get("TrainLoss", []))
        best_step = 0 if prn == args.esc_train_prn_run else (cur_tr_len - tr_start - 1)
        best_ep_his = best_step * args.tst_epoch if best_step >= 0 else -1

        is_last = (idx == len(loaded) - 1)
        note = ""

        if prn in log_info:
            li = log_info[prn]
            best_ep = li["best_ep"]
            best_rec = li["best_recall"]
            best_ndcg = li["best_ndcg"]
            adj_disp = f"{li['adj_exact']:.2f}%"
            emb_disp = f"{li['emb_exact']:.2f}%"
            end_rec = li.get("end_recall", rec_slice[-1] if len(rec_slice) == n_te else None)
        else:
            adj_disp = f"{adj_s}%"
            emb_disp = f"{emb_s}%"
            best_ep = best_ep_his
            if not is_last and 0 <= best_step < len(rec_slice):
                best_rec = rec_slice[best_step]
                best_ndcg = ndcg_slice[best_step]
            elif rec_slice:
                bi = max(range(len(rec_slice)), key=lambda i: rec_slice[i])
                best_rec = rec_slice[bi]
                best_ndcg = ndcg_slice[bi]
                if is_last:
                    note = "*末轮峰值请加--log"
            else:
                best_rec, best_ndcg = float("nan"), float("nan")
                note = "*请加--log"
            end_rec = rec_slice[-1] if len(rec_slice) == n_te else None

        rows.append({
            "prn": prn,
            "adj_int": adj_s,
            "emb_int": emb_s,
            "adj": adj_disp,
            "emb": emb_disp,
            "best_ep": best_ep,
            "mask_epoch": cur_ep,
            "n_tr": n_tr,
            "best_rec": best_rec,
            "best_ndcg": best_ndcg,
            "end_rec": end_rec,
            "min_loss": min(tr_slice) if tr_slice else float("nan"),
            "min_pre": min(pre_slice) if pre_slice else float("nan"),
            "tr_slice": tr_slice,
            "pre_slice": pre_slice,
            "rec_slice": rec_slice,
            "ndcg_slice": ndcg_slice,
            "file": path.name,
            "note": note,
        })

    # 打印汇总对比表
    print(f"\n=== LightGNN Stage 3 Pruning Summary ({his_dir}) ===")
    print(f"Reference | Teacher Recall@20 = {args.teacher_recall:.5f} | Middle-Teacher Recall@20 = {args.mtea_recall:.5f}")
    header = (
        f"{'PRN':>3} | {'Adj%':>7} | {'Emb%':>7} | {'BestEp':>6} | "
        f"{'Recall@20':>9} | {'NDCG@20':>9} | {'EndRec':>8} | "
        f"{'vs Tea':>7} | {'vs Mid':>7} | {'MinLoss':>8} | {'Note'}"
    )
    print("-" * len(header))
    print(header)
    print("-" * len(header))
    for r in rows:
        vs_tea = f"{r['best_rec'] / args.teacher_recall * 100:6.2f}%" if r["best_rec"] == r["best_rec"] else "   N/A "
        vs_mid = f"{r['best_rec'] / args.mtea_recall * 100:6.2f}%" if r["best_rec"] == r["best_rec"] else "   N/A "
        end_str = f"{r['end_rec']:.5f}" if r["end_rec"] is not None else "   -    "
        rec_str = f"{r['best_rec']:.5f}" if r["best_rec"] == r["best_rec"] else "   N/A   "
        ndcg_str = f"{r['best_ndcg']:.5f}" if r["best_ndcg"] == r["best_ndcg"] else "   N/A   "
        loss_str = f"{r['min_loss']:.5f}" if r["min_loss"] == r["min_loss"] else "  N/A   "
        print(
            f"{r['prn']:>3} | {r['adj']:>7} | {r['emb']:>7} | {r['best_ep']:>6} | "
            f"{rec_str:>9} | {ndcg_str:>9} | {end_str:>8} | "
            f"{vs_tea:>7} | {vs_mid:>7} | {loss_str:>8} | {r['note']}"
        )
    print("-" * len(header))

    # 可选：打印每轮逐 Epoch 明细
    if args.detail:
        for r in rows:
            if args.prn is not None and r["prn"] != args.prn:
                continue
            print(f"\n--- PRN {r['prn']} (Adj={r['adj']}, Emb={r['emb']}, BestEp={r['best_ep']}) ---")
            print(f"{'Ep':>4} | {'TrainLoss':>10} | {'PreLoss':>10} | {'TestRecall':>10} | {'TestNDCG':>10}")
            n_pts = max(len(r["tr_slice"]), len(r["rec_slice"]))
            for i in range(n_pts):
                ep = i * args.tst_epoch if i < r["n_tr"] else r["mask_epoch"]
                tl = f"{r['tr_slice'][i]:.5f}" if i < len(r["tr_slice"]) else "-"
                tp = f"{r['pre_slice'][i]:.5f}" if i < len(r["pre_slice"]) else "-"
                tr = f"{r['rec_slice'][i]:.5f}" if i < len(r["rec_slice"]) else "-"
                tn = f"{r['ndcg_slice'][i]:.5f}" if i < len(r["ndcg_slice"]) else "-"
                print(f"{ep:>4} | {tl:>10} | {tp:>10} | {tr:>10} | {tn:>10}")

    # 可选：导出 CSV
    if args.csv:
        with open(args.csv, "w", newline="", encoding="utf-8") as f:
            writer = csv.writer(f)
            writer.writerow(["PRN", "Adj_Pct", "Emb_Pct", "Best_Epoch", "Recall@20", "NDCG@20", "End_Recall@20", "vs_Teacher_Pct", "vs_MidTea_Pct", "Min_TrainLoss", "Min_PreLoss", "File"])
            for r in rows:
                writer.writerow([
                    r["prn"], r["adj"], r["emb"], r["best_ep"],
                    f"{r['best_rec']:.6f}", f"{r['best_ndcg']:.6f}",
                    f"{r['end_rec']:.6f}" if r["end_rec"] is not None else "",
                    f"{r['best_rec'] / args.teacher_recall * 100:.2f}",
                    f"{r['best_rec'] / args.mtea_recall * 100:.2f}",
                    f"{r['min_loss']:.6f}", f"{r['min_pre']:.6f}", r["file"],
                ])
        print(f"[Saved] CSV 已导出至: {args.csv}")

    # 可选：绘制稀疏度-精度曲线
    if args.plot:
        import matplotlib
        matplotlib.use("Agg")
        import matplotlib.pyplot as plt

        labels = [f"{r['emb_int']},{r['adj_int']}" for r in rows]
        recs = [r["best_rec"] for r in rows]
        ndcgs = [r["best_ndcg"] for r in rows]
        x = list(range(len(rows)))

        fig, ax1 = plt.subplots(figsize=(10, 5), dpi=150)
        l1 = ax1.plot(x, recs, "o-", color="#1f77b4", linewidth=2, label="Student Recall@20")
        l2 = ax1.axhline(args.teacher_recall, color="#d62728", linestyle="--", label=f"Teacher Recall@20 ({args.teacher_recall:.4f})")
        l3 = ax1.axhline(args.mtea_recall, color="#2ca02c", linestyle=":", label=f"Mid-Teacher Recall@20 ({args.mtea_recall:.4f})")
        ax1.set_xlabel("Preservation Ratio % (Emb, Edge)")
        ax1.set_ylabel("Recall@20", color="#1f77b4")
        ax1.set_xticks(x)
        ax1.set_xticklabels(labels, rotation=30)
        ax1.grid(True, alpha=0.3)

        ax2 = ax1.twinx()
        l4 = ax2.plot(x, ndcgs, "s--", color="#ff7f0e", linewidth=1.8, label="Student NDCG@20")
        ax2.set_ylabel("NDCG@20", color="#ff7f0e")

        lines = l1 + [l2, l3] + l4
        ax1.legend(lines, [l.get_label() for l in lines], loc="lower left")
        plt.title("LightGNN Stage 3 Pruning Performance on ML-20M")
        plt.tight_layout()
        plt.savefig(args.plot)
        print(f"[Saved] 稀疏度-精度曲线图已保存至: {args.plot}")


def main():
    parser = argparse.ArgumentParser(description="Parse and compare LightGNN .his files.")
    parser.add_argument("--his_dir", type=str, default="./outModels/ml20m/stage3_student_agg", help="存放 Stage 3 .his 文件的目录")
    parser.add_argument("--file", type=str, default=None, help="单独查看某一个 .his 文件（如 Stage 1/2）")
    parser.add_argument("--log", type=str, default=None, help="可选：Stage 3 训练日志路径，用于补全末轮精确峰值")
    parser.add_argument("--series", type=str, default="2nd_best_w_edge_wei", help="筛选系列前缀（默认 2nd_best_w_edge_wei）")
    parser.add_argument("--mask_epoch", type=int, default=45, help="每轮 PRN 的 mask_epoch")
    parser.add_argument("--tst_epoch", type=int, default=5, help="测试间隔 tstEpoch")
    parser.add_argument("--teacher_recall", type=float, default=0.1396, help="Stage 1 Teacher Recall@20 基准")
    parser.add_argument("--mtea_recall", type=float, default=0.14726, help="Stage 2 Middle-Teacher Recall@20 基准")
    parser.add_argument("--detail", action="store_true", help="打印每个 PRN 内部逐 Epoch 收敛曲线")
    parser.add_argument("--prn", type=int, default=None, help="配合 --detail 只看指定 PRN 轮次")
    parser.add_argument("--csv", type=str, default=None, help="导出对比表为 CSV 文件")
    parser.add_argument("--plot", type=str, default=None, help="绘制稀疏度-精度曲线图并保存为 PNG")
    parser.add_argument("--epoch_list", type=str, default=None, help="动态 epoch 列表（逗号分隔，兼容以0开头），如 0,80,80,80,80,80,100,100,100,120,120,130,140")
    parser.add_argument("--esc_train_prn_run", type=int, default=-1, help="跳过训练的 PRN 轮次（如 1）")
    args = parser.parse_args()

    if args.file:
        inspect_single_file(Path(args.file), args.tst_epoch)
    else:
        analyze_stage3_dir(args)


if __name__ == "__main__":
    main()