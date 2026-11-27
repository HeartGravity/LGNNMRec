import csv
import io
import pickle
from pathlib import Path

import numpy as np
from scipy.sparse import issparse

from db.import_common import (
    MATRIX_DIR, PROCESSED_DIR, acquire_import_lock, connect, parser, read_manifest, require_hash, settings,
)


SPLITS = {'train': 'trnMat.pkl', 'valid': 'valMat.pkl', 'test': 'tstMat.pkl'}


def read_map(path, id_field, index_field, size):
    with path.open(encoding='utf-8-sig', newline='') as file:
        pairs = sorted((int(row[index_field]), int(row[id_field])) for row in csv.DictReader(file))
    ids = [value for _, value in pairs]
    if [index for index, _ in pairs] != list(range(size)) or len(set(ids)) != size or any(i <= 0 for i in ids):
        raise ValueError(f'Invalid or non-contiguous index map: {path}')
    return np.array(ids, dtype=np.int64)


def check_split(processed_dir, matrix_dir, manifest, split, pkl_name):
    source = processed_dir / f'{split}.npz'
    require_hash(source, manifest['split_sha256'][split])
    expected_shape = (manifest['n_users'], manifest['n_items'])
    with np.load(source, allow_pickle=False) as data:
        users, items, scores, timestamps = (data[key] for key in ('user', 'item', 'rating', 'timestamp'))
    count = manifest['split_counts'][split]
    if any(array.shape != (count,) for array in (users, items, scores, timestamps)):
        raise ValueError(f'Unexpected array shape or row count: {source}')
    if any(array.dtype.kind not in 'iu' for array in (users, items, timestamps)):
        raise ValueError(f'Expected integer IDs and timestamps: {source}')
    if ((users < 0) | (users >= expected_shape[0])).any() or ((items < 0) | (items >= expected_shape[1])).any():
        raise ValueError(f'Model index outside the declared shape: {source}')
    if not (np.isfinite(scores) & (scores >= 4) & (scores <= 5) & ((scores * 2) == np.trunc(scores * 2))).all():
        raise ValueError(f'Unexpected training or evaluation rating: {source}')
    if split == 'train' and (np.unique(users).size, np.unique(items).size) != expected_shape:
        raise ValueError('The model maps contain indices that do not occur in train.npz')

    # Python pickle may execute code. These paths must point to trusted artifacts.
    with (matrix_dir / pkl_name).open('rb') as file:
        matrix = pickle.load(file)
    if not issparse(matrix) or matrix.shape != expected_shape or matrix.nnz != count:
        raise ValueError(f'Unexpected sparse shape or row count: {pkl_name}')
    matrix = matrix.tocoo()
    width = expected_shape[1]
    keys = np.sort(users.astype(np.int64) * width + items)
    if (keys[1:] == keys[:-1]).any() or not (matrix.data == 1).all():
        raise ValueError(f'Duplicate or non-binary model interaction: {split}')
    if not np.array_equal(keys, np.sort(matrix.row.astype(np.int64) * width + matrix.col)):
        raise ValueError(f'NPZ and training PKL disagree: {split}')
    print(f'{split}: {count:,} pairs match {pkl_name}', flush=True)
    return users, items, (scores * 2).astype(np.int64), timestamps


def copy_map(conn, table, ids):
    with conn.cursor().copy(f'COPY {table} (source_id, model_idx) FROM STDIN') as copy:
        for index, source_id in enumerate(ids):
            copy.write_row((int(source_id), index))


def copy_split(conn, split, arrays, user_ids, movie_ids):
    users, items, half_stars, timestamps = arrays
    with conn.cursor().copy('COPY split_pairs (user_id, movie_id, half_stars, unix_time, model_split) FROM STDIN') as copy:
        for start in range(0, users.size, 100_000):
            chunk = slice(start, start + 100_000)
            data = np.column_stack((user_ids[users[chunk]], movie_ids[items[chunk]], half_stars[chunk], timestamps[chunk]))
            text = io.StringIO()
            np.savetxt(text, data, fmt=f'%d\t%d\t%d\t%d\t{split}')
            copy.write(text.getvalue())


def import_training(config, processed_dir, matrix_dir, *, check_only=False):
    manifest = read_manifest(processed_dir)
    user_ids = read_map(processed_dir / 'user_map.csv', 'user_id', 'user_idx', manifest['n_users'])
    movie_ids = read_map(processed_dir / 'movie_map.csv', 'movie_id', 'item_idx', manifest['n_items'])
    if check_only:
        for split, pkl_name in SPLITS.items():
            check_split(processed_dir, matrix_dir, manifest, split, pkl_name)
        return

    with connect(config) as conn:
        acquire_import_lock(conn)
        raw_counts = conn.execute('''
            SELECT (SELECT count(*) FROM lightgnn.movielens_users),
                   (SELECT count(*) FROM lightgnn.movies), (SELECT count(*) FROM lightgnn.ratings)
        ''').fetchone()
        expected_raw = (manifest['raw_users'], manifest['raw_movies'], manifest['raw_ratings'])
        if raw_counts != expected_raw:
            raise ValueError(f'Import the matching raw dataset first: found {raw_counts}, expected {expected_raw}')
        conn.execute('''
            CREATE TEMP TABLE import_user_map (source_id integer PRIMARY KEY, model_idx integer) ON COMMIT DROP;
            CREATE TEMP TABLE import_item_map (source_id integer PRIMARY KEY, model_idx integer) ON COMMIT DROP;
            CREATE TEMP TABLE split_pairs (
                user_id integer, movie_id integer, half_stars smallint, unix_time bigint, model_split text
            ) ON COMMIT DROP;
        ''')
        copy_map(conn, 'import_user_map', user_ids)
        copy_map(conn, 'import_item_map', movie_ids)
        for split, pkl_name in SPLITS.items():
            copy_split(conn, split, check_split(processed_dir, matrix_dir, manifest, split, pkl_name), user_ids, movie_ids)

        conn.execute('CREATE UNIQUE INDEX ON split_pairs (user_id, movie_id)')
        conn.execute('ANALYZE split_pairs')
        missing_or_mismatched = conn.execute('''
            SELECT source.user_id, source.movie_id
            FROM split_pairs AS source
            LEFT JOIN lightgnn.ratings AS rated USING (user_id, movie_id)
            WHERE rated.user_id IS NULL OR rated.rating * 2 <> source.half_stars
                OR rated.rated_at <> to_timestamp(source.unix_time)
            LIMIT 1
        ''').fetchone()
        if missing_or_mismatched:
            raise ValueError(f'Training rating or timestamp disagrees with the raw import: {missing_or_mismatched}')
        for table, id_field, index_field, staging, count in (
            ('movielens_users', 'user_id', 'user_idx', 'import_user_map', user_ids.size),
            ('movies', 'movie_id', 'item_idx', 'import_item_map', movie_ids.size),
        ):
            conn.execute(f'''
                UPDATE lightgnn.{table} AS target SET {index_field} = source.model_idx
                FROM {staging} AS source WHERE target.{id_field} = source.source_id
                  AND target.{index_field} IS DISTINCT FROM source.model_idx
            ''')
            matched, indexed = conn.execute(f'''
                SELECT count(source.source_id), count(target.{index_field})
                FROM lightgnn.{table} AS target LEFT JOIN {staging} AS source
                  ON target.{id_field} = source.source_id AND target.{index_field} = source.model_idx
            ''').fetchone()
            if matched != count or indexed != count:
                raise ValueError(f'{table} model mapping conflicts with the source map')

        print('Merge model split labels and refresh movie_stats', flush=True)
        changed = conn.execute('''
            UPDATE lightgnn.ratings AS target SET model_split = source.model_split
            FROM split_pairs AS source WHERE target.user_id = source.user_id AND target.movie_id = source.movie_id
              AND target.model_split IS DISTINCT FROM source.model_split
        ''').rowcount
        actual = dict(conn.execute('''
            SELECT model_split, count(*) FROM lightgnn.ratings
            WHERE model_split IS NOT NULL GROUP BY model_split
        ''').fetchall())
        if actual != manifest['split_counts']:
            raise ValueError(f'Training split counts do not match the manifest: {actual}')
        conn.execute('CALL lightgnn.refresh_movie_stats()')
    print(f'Training import: {user_ids.size:,} users, {movie_ids.size:,} movies, {changed:,} split labels written.')


def main():
    args_parser = parser('Check and import model indices and training/evaluation splits.')
    args_parser.add_argument('--processed-dir', type=Path, default=PROCESSED_DIR)
    args_parser.add_argument('--matrix-dir', type=Path, default=MATRIX_DIR)
    args_parser.add_argument('--check-only', action='store_true', help='Check disk inputs without connecting to PostgreSQL')
    args = args_parser.parse_args()
    import_training(settings(args.env_file), args.processed_dir, args.matrix_dir, check_only=args.check_only)


if __name__ == '__main__':
    main()
