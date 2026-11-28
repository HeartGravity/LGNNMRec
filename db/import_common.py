import argparse
import hashlib
import json
import os
from pathlib import Path

import psycopg
from dotenv import dotenv_values


ROOT = Path(__file__).resolve().parents[1]
RAW_DIR = ROOT / 'ori_data' / 'ml-20m'
PROCESSED_DIR = ROOT.parent / 'LightGCN-PyTorch-master' / 'data' / 'ml-20m'
MATRIX_DIR = ROOT / 'Datasets' / 'sparse_ml20m'
MODELS_DIR = ROOT / 'outModels'
ENV_FILE = ROOT / '.env'
LOCK_ID = 844_200_021


def parser(description):
    result = argparse.ArgumentParser(description=description)
    result.add_argument('--env-file', type=Path, default=ENV_FILE)
    return result


def settings(path):
    local = dotenv_values(path, encoding='utf-8-sig', interpolate=False) if path.is_file() else {}
    return {**{key: value for key, value in local.items() if value is not None}, **os.environ}


def connection_options(config):
    return {
        'host': config.get('POSTGRES_HOST', '127.0.0.1'),
        'port': config.get('POSTGRES_PORT', '5432'),
        'dbname': config.get('POSTGRES_DB', 'lightgnn'),
        'user': config.get('POSTGRES_USER', 'lightgnn'),
        'password': config.get('POSTGRES_PASSWORD'),
        'connect_timeout': 10,
    }


def connect(config, *, autocommit=False):
    return psycopg.connect(
        **connection_options(config),
        application_name='lightgnn-import',
        autocommit=autocommit,
    )


def acquire_import_lock(conn):
    if not conn.execute('SELECT pg_try_advisory_lock(%s)', (LOCK_ID,)).fetchone()[0]:
        raise RuntimeError('Another LightGNN import is running for this database.')


def read_manifest(processed_dir):
    path = processed_dir / 'manifest.json'
    manifest = json.loads(path.read_text(encoding='utf-8-sig'))
    if manifest.get('dataset') != 'ml-20m' or manifest.get('schema_version') != 1:
        raise ValueError(f'Unsupported MovieLens manifest: {path}')
    return manifest


def sha256(path):
    with path.open('rb') as file:
        return hashlib.file_digest(file, 'sha256').hexdigest()


def require_hash(path, expected):
    if sha256(path) != expected.lower():
        raise ValueError(f'SHA-256 mismatch: {path}')
