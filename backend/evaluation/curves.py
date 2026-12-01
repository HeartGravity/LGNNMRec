import json
from pathlib import Path

from export_curves import load_summary_csv

from ..schemas.evaluation import CurvePoint, CurveSelection, EvaluationCurves
from .metrics import SPLITS


LINES = ("v1_no_ureg", "v2_full_lightgnn")


def fraction(value) -> float | None:
    return None if value is None else float(value) / 100


def export_point(row: dict, online: dict[str, bool], *, baseline: bool) -> CurvePoint:
    meta = row.get("meta") or {}
    exports = meta.get("exports") or {}
    mobile = (meta if baseline else row).get("mobile") or {}
    key = row["name"] if baseline else row["model_name"]
    return CurvePoint(
        model_key=key, is_online_enabled=online.get(key, False),
        prn_step=None if baseline else row["prn"], recall20=row.get("recall20"), ndcg20=row.get("ndcg20"),
        edge_preserve_ratio=meta.get("edge_preserve_ratio") if baseline else fraction(row.get("actual_edge_ratio_pct")),
        emb_preserve_ratio=meta.get("emb_preserve_ratio") if baseline else fraction(row.get("actual_emb_ratio_pct")),
        target_edge_ratio=fraction(row.get("csv_adj_pct")), target_emb_ratio=fraction(row.get("csv_emb_pct")),
        recall_vs_teacher_pct=row.get("vs_teacher_pct"), recall_vs_mid_teacher_pct=row.get("vs_mid_teacher_pct"),
        raw_ckpt_mib=(meta if baseline else row).get("raw_ckpt_mb"),
        disk_fp16_mib=(exports.get("fp16") or {}).get("size_mb") if baseline else row.get("fp16_mb"),
        disk_fp32_mib=(exports.get("fp32") or {}).get("size_mb") if baseline else row.get("fp32_mb"),
        mobile_sparse_mib=mobile.get("item_init_sparse_fp16_mb"), mobile_int8_mib=mobile.get("item_final_dense_int8_mb"),
    )


def registry_point(row: dict) -> CurvePoint:
    meta = row["metrics_json"]
    dev = meta.get("development_metrics") or {}
    mobile_bytes = ((meta.get("mobile_assets") or {}).get("item_final_int8") or {}).get("bytes")
    return CurvePoint(
        model_key=row["model_key"], is_online_enabled=row["is_online_enabled"], prn_step=row["prn_step"],
        recall20=dev.get("recall20", row["recall20"]), ndcg20=dev.get("ndcg20", row["ndcg20"]),
        edge_preserve_ratio=row["edge_preserve_ratio"], emb_preserve_ratio=row["emb_preserve_ratio"],
        disk_fp16_mib=row["disk_fp16_mb"], disk_fp32_mib=row["disk_fp32_mb"],
        mobile_sparse_mib=row["mobile_item_sparse_mb"], mobile_int8_mib=mobile_bytes / 2**20 if mobile_bytes is not None else None,
    )


TRAINING_FILES = {
    "v1_no_ureg": ("v1", "stage3_agg_summary.csv"),
    "v2_full_lightgnn": ("v2", "stage3_agg_v2_summary.csv"),
}


def training_csv_points(directory: Path, line: str, registered: list[CurvePoint]) -> list[CurvePoint]:
    prefix, filename = TRAINING_FILES[line]
    path = directory / filename
    if not path.is_file():
        return []
    points = {point.model_key: point for point in registered}
    for step, row in load_summary_csv(path).items():
        key = f"{prefix}_prn{step:02d}"
        existing = points.get(key) or CurvePoint(model_key=key, is_online_enabled=False, prn_step=step)
        points[key] = CurvePoint.model_validate({
            **existing.model_dump(), "recall20": row["recall20"], "ndcg20": row["ndcg20"],
            "target_edge_ratio": fraction(row["csv_adj_pct"]), "target_emb_ratio": fraction(row["csv_emb_pct"]),
            "recall_vs_teacher_pct": row["vs_teacher_pct"], "recall_vs_mid_teacher_pct": row["vs_mid_teacher_pct"],
        })
    return list(points.values())


def read_curves(
    path: Path, rows: list[dict], selection: CurveSelection, training_root: Path | None = None,
) -> EvaluationCurves:
    lines = LINES if selection == "all" else (selection,)
    series = {line: [] for line in lines}
    baselines = {}
    try:
        content = path.read_text(encoding="utf-8-sig")
    except FileNotFoundError:
        source = "registry_fallback"
        for row in rows:
            if row["stage"] in ("teacher", "mid_teacher"):
                baselines.setdefault(row["stage"], registry_point(row))
            elif row["stage"] == "student":
                line = "v2_full_lightgnn" if row["version_line"] == "v2_full" else row["version_line"]
                if line in series:
                    series[line].append(registry_point(row))
        if training_root is not None:
            for line in lines:
                checkpoints = training_csv_points(training_root, line, series[line])
                if checkpoints:
                    source = "training_csv"
                    series[line] = checkpoints
    else:
        source = "pareto_json"
        payload = json.loads(content)
        online = {row["model_key"]: row["is_online_enabled"] for row in rows}
        for stage in ("teacher", "mid_teacher"):
            baselines[stage] = export_point(payload["baselines"][stage], online, baseline=True)
        for line in lines:
            series[line] = [export_point(row, online, baseline=False) for row in payload[line]]
    for points in series.values():
        points.sort(key=lambda p: (p.prn_step is None, p.prn_step, p.model_key))
    return EvaluationCurves(source=source, dataset="ml-20m", metric_split=SPLITS["test"], baselines=baselines, series=series)
