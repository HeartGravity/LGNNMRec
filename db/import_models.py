import csv
import json
import re
from pathlib import Path

import numpy as np
from psycopg.types.json import Jsonb

from db.import_common import (
    MODELS_DIR, PROCESSED_DIR, ROOT, acquire_import_lock, connect, parser, read_manifest, settings, sha256,
)


def asset(root, path):
    return {'path': path.relative_to(root).as_posix(), 'bytes': path.stat().st_size, 'sha256': sha256(path)}


def check_npz(path, expected):
    with np.load(path, allow_pickle=False) as data:
        for key, value in expected.items():
            if not np.array_equal(data[key], value):
                raise ValueError(f'{path}: incorrect {key}')


def discover(models_dir, processed_dir, summary_path):
    manifest = read_manifest(processed_dir)
    development = {}
    if summary_path is not None:
        with summary_path.open(encoding='utf-8-sig', newline='') as csv_file:
            development = {int(row['PRN']): row for row in csv.DictReader(csv_file)}
    mobile_root = models_dir / 'mobile'
    metas = sorted(models_dir.glob('core_fp16/*/meta.json')) + sorted(models_dir.glob('*mid_teacher*/meta.json'))
    if not metas:
        raise ValueError(f'No model manifests found in {models_dir}')
    seen = set()
    for path in metas:
        meta = json.loads(path.read_text(encoding='utf-8-sig'))
        name, stage = meta['name'], meta['stage']
        if name != path.parent.name or name in seen:
            raise ValueError(f'Invalid or duplicate model key: {path}')
        seen.add(name)
        if (meta['n_users'], meta['n_items']) != (manifest['n_users'], manifest['n_items']):
            raise ValueError(f'Model has the wrong MovieLens dimensions: {path}')
        pruned = re.fullmatch(r'v([12])_prn(\d+)', name)
        if stage == 'student' and not pruned:
            raise ValueError(f'Invalid student model name: {name}')
        step = int(pruned[2]) if pruned else None
        version = {'1': 'v1_no_ureg', '2': 'v2_full'}[pruned[1]] if pruned else 'baseline'
        artifacts = {}
        for precision in ('fp16', 'fp32'):
            export = meta['exports'].get(precision)
            if export is None:
                continue
            filename = export['file']
            if Path(filename).name != filename or Path(filename).suffix != '.npz':
                raise ValueError(f'Invalid artifact filename in {path}')
            model = path.parent / filename
            if precision == 'fp32' and not model.is_file():
                continue
            total_nodes = meta['n_users'] + meta['n_items']
            expected = {key: meta[key] for key in ('n_users', 'n_items', 'dim', 'gnn_layer', 'residual')}
            expected['emb_shape'] = (total_nodes, meta['dim'])
            expected['adj_shape'] = ((meta['n_users'], meta['n_items']) if export.get('bipartite_half')
                                     else (total_nodes, total_nodes))
            check_npz(model, expected)
            artifacts[precision] = {**asset(models_dir, model), 'parity': export.get('parity')}
        if 'fp16' not in artifacts:
            raise ValueError(f'Missing FP16 artifact for {name}')
        mobile = {}
        for kind, filename in (
            ('item_init_sparse_fp16', 'mobile_item_init_sparse_fp16.npz'),
            ('item_final_int8', 'mobile_item_final_int8.npz'),
        ):
            model = mobile_root / name / filename
            if model.is_file():
                expected = {key: meta[key] for key in ('n_items', 'dim')}
                if kind == 'item_init_sparse_fp16':
                    expected['shape'] = (meta['n_items'], meta['dim'])
                check_npz(model, expected)
                mobile[kind] = asset(models_dir, model)
        report = {
            'manifest_path': path.relative_to(models_dir).as_posix(),
            'dataset_fingerprint': manifest['fingerprint'],
            'n_users': meta['n_users'], 'n_items': meta['n_items'], 'dim': meta['dim'],
            'aggregation': meta['agg'], 'residual': meta['residual'],
            'emb_nnz': meta['emb_nnz'], 'edge_nnz': meta['edge_nnz'], 'orig_edges': meta['orig_edges'],
            'artifacts': artifacts, 'mobile_assets': mobile,
        }
        if version == 'v2_full' and step in development:
            row = development[step]
            report['development_metrics'] = {
                'split': 'tstMat.pkl (checkpoint selection)',
                'recall20': float(row['Recall@20']), 'ndcg20': float(row['NDCG@20']),
            }
        yield (name, name, stage, version, step, meta['gnn_layer'], stage != 'mid_teacher',
               meta['emb_preserve_ratio'], meta['edge_preserve_ratio'],
               artifacts['fp16']['bytes'] / 2**20,
               artifacts['fp32']['bytes'] / 2**20 if 'fp32' in artifacts else None,
               mobile['item_init_sparse_fp16']['bytes'] / 2**20 if 'item_init_sparse_fp16' in mobile else None,
               artifacts['fp16']['path'], Jsonb(report))
    if mobile_root.is_dir():
        orphaned = {path.parent.name for path in mobile_root.glob('*/*.npz')} - seen
        if orphaned:
            raise ValueError(f'Mobile model groups without a model registry key: {sorted(orphaned)}')


def import_models(config, models_dir, processed_dir, summary_path, *, check_only=False):
    rows = list(discover(models_dir, processed_dir, summary_path))
    mobile_count = sum(len(row[-1].obj['mobile_assets']) for row in rows)
    if not check_only:
        with connect(config) as conn:
            acquire_import_lock(conn)
            conn.cursor().executemany('''
                INSERT INTO lightgnn.model_registry AS target (
                    model_key, display_name, stage, version_line, prn_step, gnn_layer, is_online_enabled,
                    emb_preserve_ratio, edge_preserve_ratio, disk_fp16_mb, disk_fp32_mb,
                    mobile_item_sparse_mb, artifact_relpath, metrics_json
                ) VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s)
                ON CONFLICT (model_key) DO UPDATE SET
                    stage = EXCLUDED.stage, version_line = EXCLUDED.version_line, prn_step = EXCLUDED.prn_step,
                    gnn_layer = EXCLUDED.gnn_layer, emb_preserve_ratio = EXCLUDED.emb_preserve_ratio,
                    edge_preserve_ratio = EXCLUDED.edge_preserve_ratio, disk_fp16_mb = EXCLUDED.disk_fp16_mb,
                    disk_fp32_mb = EXCLUDED.disk_fp32_mb, mobile_item_sparse_mb = EXCLUDED.mobile_item_sparse_mb,
                    artifact_relpath = EXCLUDED.artifact_relpath,
                    metrics_json = target.metrics_json || EXCLUDED.metrics_json, updated_at = now()
            ''', rows)
            conn.execute('''
                UPDATE lightgnn.model_registry SET is_default = true
                WHERE model_key = 'v2_prn11' AND is_online_enabled
                  AND NOT EXISTS (SELECT 1 FROM lightgnn.model_registry WHERE is_default)
            ''')
    print(f'{"Validated" if check_only else "Registered"} {len(rows)} models and {mobile_count} mobile assets.')


def main():
    args_parser = parser('Validate and register exported server and mobile model files.')
    args_parser.add_argument('--models-dir', type=Path, default=MODELS_DIR)
    args_parser.add_argument('--processed-dir', type=Path, default=PROCESSED_DIR)
    args_parser.add_argument('--development-summary', type=Path, default=ROOT / 'stage3_agg_v2_summary.csv')
    args_parser.add_argument('--check-only', action='store_true')
    args = args_parser.parse_args()
    import_models(settings(args.env_file), args.models_dir, args.processed_dir, args.development_summary,
                  check_only=args.check_only)


if __name__ == '__main__':
    main()
