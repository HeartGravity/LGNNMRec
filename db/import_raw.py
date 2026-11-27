import csv
from functools import partial
from pathlib import Path

from db.import_common import (
    PROCESSED_DIR, RAW_DIR, acquire_import_lock, connect, parser, read_manifest, require_hash, settings,
)


def copy_csv(conn, path, header, statement):
    with path.open(encoding='utf-8-sig', newline='') as csv_file:
        if next(csv.reader(csv_file), None) != header:
            raise ValueError(f'Unexpected header in {path}')
    with path.open('rb') as source, conn.cursor().copy(statement) as copy:
        for chunk in iter(partial(source.read, 1024 * 1024), b''):
            copy.write(chunk)


def import_raw(config, raw_dir, processed_dir, *, check_only=False):
    manifest = read_manifest(processed_dir)
    files = {
        'movies.csv': (['movieId', 'title', 'genres'], 'raw_movies'),
        'links.csv': (['movieId', 'imdbId', 'tmdbId'], 'raw_links'),
        'ratings.csv': (['userId', 'movieId', 'rating', 'timestamp'], 'raw_ratings'),
    }
    for name in files:
        require_hash(raw_dir / name, manifest['source_files'][name]['sha256'])
    if check_only:
        print('Validated the source hashes for movies.csv, links.csv and ratings.csv.')
        return

    with connect(config) as conn:
        acquire_import_lock(conn)
        conn.execute('''
            CREATE TEMP TABLE raw_movies (movie_id integer PRIMARY KEY, title text, genres text) ON COMMIT DROP;
            CREATE TEMP TABLE raw_links (movie_id integer PRIMARY KEY, imdb_digits text, tmdb_id integer) ON COMMIT DROP;
            CREATE TEMP TABLE raw_ratings (user_id integer, movie_id integer, rating numeric, unix_time bigint) ON COMMIT DROP;
        ''')
        for name, (header, table) in files.items():
            print(f'COPY {name}', flush=True)
            copy_csv(conn, raw_dir / name, header, f'COPY {table} FROM STDIN WITH (FORMAT csv, HEADER true, ENCODING \'UTF8\')')

        observed = conn.execute('''
            SELECT (SELECT count(*) FROM raw_movies), (SELECT count(*) FROM raw_links),
                   (SELECT count(*) FROM raw_ratings), (SELECT count(DISTINCT user_id) FROM raw_ratings)
        ''').fetchone()
        expected = (manifest['raw_movies'], manifest['raw_movies'], manifest['raw_ratings'], manifest['raw_users'])
        if observed != expected:
            raise ValueError(f'Unexpected raw import counts: {observed}; expected {expected}')

        conn.execute('''
            INSERT INTO lightgnn.movies AS target (movie_id, title, release_year, genres, imdb_id, tmdb_id)
            SELECT movie.movie_id, movie.title,
                   CASE WHEN info.release_year BETWEEN 1870 AND 2100 THEN info.release_year END,
                   CASE WHEN movie.genres = '(no genres listed)' OR movie.genres IS NULL THEN ARRAY[]::text[]
                        ELSE string_to_array(movie.genres, '|') END,
                   CASE WHEN link.imdb_digits <> '' THEN 'tt' || link.imdb_digits END, link.tmdb_id
            FROM raw_movies AS movie
            JOIN raw_links AS link USING (movie_id)
            CROSS JOIN LATERAL (SELECT substring(movie.title FROM '\\(([0-9]{4})\\)[[:space:]]*$')::smallint) AS info(release_year)
            ON CONFLICT (movie_id) DO UPDATE SET title = EXCLUDED.title, release_year = EXCLUDED.release_year,
                genres = EXCLUDED.genres, imdb_id = EXCLUDED.imdb_id, tmdb_id = EXCLUDED.tmdb_id
            WHERE (target.title, target.release_year, target.genres, target.imdb_id, target.tmdb_id)
                IS DISTINCT FROM (EXCLUDED.title, EXCLUDED.release_year, EXCLUDED.genres, EXCLUDED.imdb_id, EXCLUDED.tmdb_id)
        ''')
        if conn.execute('SELECT count(*) FROM raw_movies JOIN raw_links USING (movie_id)').fetchone()[0] != observed[0]:
            raise ValueError('movies.csv and links.csv disagree on movie IDs')
        conn.execute('''
            INSERT INTO lightgnn.movielens_users (user_id) SELECT DISTINCT user_id FROM raw_ratings
            ON CONFLICT (user_id) DO NOTHING
        ''')
        print('Merge raw ratings', flush=True)
        changed = conn.execute('''
            INSERT INTO lightgnn.ratings AS target (user_id, movie_id, rating, rated_at)
            SELECT user_id, movie_id, rating, to_timestamp(unix_time) FROM raw_ratings
            ON CONFLICT (user_id, movie_id) DO UPDATE SET rating = EXCLUDED.rating, rated_at = EXCLUDED.rated_at
            WHERE (target.rating, target.rated_at) IS DISTINCT FROM (EXCLUDED.rating, EXCLUDED.rated_at)
        ''').rowcount
    print(f'Raw import: {observed[3]:,} users, {observed[0]:,} movies, {observed[2]:,} ratings validated, {changed:,} ratings written.')


def main():
    args_parser = parser('Import the original MovieLens-20M catalog and ratings.')
    args_parser.add_argument('--raw-dir', type=Path, default=RAW_DIR)
    args_parser.add_argument('--processed-dir', type=Path, default=PROCESSED_DIR)
    args_parser.add_argument('--check-only', action='store_true')
    args = args_parser.parse_args()
    import_raw(settings(args.env_file), args.raw_dir, args.processed_dir, check_only=args.check_only)


if __name__ == '__main__':
    main()
