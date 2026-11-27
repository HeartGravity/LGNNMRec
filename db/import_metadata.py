import asyncio
import json
from collections import Counter
from contextlib import AsyncExitStack
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path

import httpx
from psycopg.types.json import Jsonb

from db.import_common import ROOT, acquire_import_lock, connect, parser, settings
from db.metadata_api import DailyQuota, Metadata, Provider, ProviderPaused, normalize_omdb, normalize_tmdb


METADATA_UPSERT = '''
    INSERT INTO lightgnn.movie_metadata AS old (
        provider, provider_movie_id, language, fetch_status, response_imdb_id, title, original_title,
        overview, release_date, runtime_minutes, directors, cast_names, tmdb_rating, vote_count,
        poster_path, backdrop_path, poster_url, fetched_at, payload
    ) VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s)
    ON CONFLICT (provider, provider_movie_id, language) DO UPDATE SET
        fetch_status = EXCLUDED.fetch_status, response_imdb_id = EXCLUDED.response_imdb_id,
        title = EXCLUDED.title, original_title = EXCLUDED.original_title, overview = EXCLUDED.overview,
        release_date = EXCLUDED.release_date, runtime_minutes = EXCLUDED.runtime_minutes,
        directors = EXCLUDED.directors, cast_names = EXCLUDED.cast_names,
        tmdb_rating = EXCLUDED.tmdb_rating, vote_count = EXCLUDED.vote_count, poster_path = EXCLUDED.poster_path,
        backdrop_path = EXCLUDED.backdrop_path, poster_url = EXCLUDED.poster_url,
        fetched_at = EXCLUDED.fetched_at, payload = EXCLUDED.payload
    WHERE (old.fetch_status <> 'ok' OR EXCLUDED.fetch_status = 'ok')
      AND (EXCLUDED.fetched_at >= old.fetched_at OR (old.fetch_status <> 'ok' AND EXCLUDED.fetch_status = 'ok'))
'''


@dataclass(frozen=True)
class CatalogMovie:
    movie_id: int
    imdb_id: str | None
    tmdb_id: int | None
    resolved_tmdb_id: int | None


CATALOG_COLUMNS = 'movie.movie_id, movie.imdb_id, movie.tmdb_id, movie.resolved_tmdb_id'


def persist(conn, records, resolutions):
    with conn.transaction():
        if records:
            conn.cursor().executemany(METADATA_UPSERT, [
                (*r.key, r.status, r.imdb_id, r.title, r.original_title, r.overview, r.release_date,
                 r.runtime, r.directors, r.cast, r.tmdb_rating, r.vote_count, r.poster_path, r.backdrop_path,
                 r.poster_url, r.fetched_at, Jsonb(r.payload) if r.payload is not None else None)
                for r in records
            ])
        if resolutions:
            conn.cursor().executemany('''
                UPDATE lightgnn.movies SET resolved_tmdb_id = %s
                WHERE movie_id = %s AND imdb_id = %s AND resolved_tmdb_id IS DISTINCT FROM %s
            ''', [(resolved_id, movie.movie_id, movie.imdb_id, resolved_id) for movie, resolved_id in resolutions])


def load_results(config, path, language):
    report = json.loads(path.read_text(encoding='utf-8-sig'))
    fetched_at = datetime.fromisoformat(report['generated_at'])
    if fetched_at.tzinfo is None:
        raise ValueError('results.json needs a timezone in generated_at')
    records, resolutions = {}, []
    with connect(config, autocommit=True) as conn:
        acquire_import_lock(conn)
        for entry in report['movies']:
            row = conn.execute(f'SELECT {CATALOG_COLUMNS} FROM lightgnn.movies AS movie WHERE movie_id = %s',
                               (entry['movie_id'],)).fetchone()
            if row is None:
                raise ValueError(f"MovieLens ID {entry['movie_id']} missing from the raw import")
            movie = CatalogMovie(*row)
            if (movie.imdb_id, movie.tmdb_id) != (entry.get('imdb_id'), entry.get('tmdb_id')):
                raise ValueError(f'External IDs in results.json disagree with movie {movie.movie_id}')
            for provider, result in entry['providers'].items():
                if result.get('status') != 'ok':
                    continue
                if provider == 'tmdb':
                    provider_id = int(result['resolved_tmdb_id'])
                    record = normalize_tmdb(str(provider_id), language, result['raw'])
                    if movie.imdb_id and record.imdb_id and record.imdb_id != movie.imdb_id:
                        raise ValueError(f'TMDB IMDb mismatch for movie {movie.movie_id}')
                    if provider_id != movie.tmdb_id:
                        if not movie.imdb_id or record.imdb_id != movie.imdb_id:
                            raise ValueError(f'Unverified replacement TMDB ID for movie {movie.movie_id}')
                        resolutions.append((movie, provider_id))
                elif provider == 'omdb' and movie.imdb_id:
                    record = normalize_omdb(movie.imdb_id, result['raw'])
                else:
                    continue
                if record.status != 'ok':
                    raise ValueError(f'{provider} response ID does not match movie {movie.movie_id}')
                record.fetched_at = fetched_at
                records[record.key] = record
        persist(conn, list(records.values()), resolutions)
    print(f'Imported {len(records)} provider/language records from the report.')


class MetadataRun:
    def __init__(self, tmdb, omdb, tmdb_params, omdb_key, cached, retry_terminal):
        self.tmdb = tmdb
        self.omdb = omdb
        self.tmdb_params = tmdb_params
        self.omdb_key = omdb_key
        self.cached = cached
        self.retry_terminal = retry_terminal
        self.inflight = {}
        self.refreshed = set()
        self.pending = {}

    async def fetch(self, provider, provider_id, language):
        key = provider.name, provider_id, language
        if key in self.refreshed:
            return self.cached[key]
        previous = self.cached.get(key)
        if previous and (previous.status == 'ok' or (
            not self.retry_terminal and previous.status in ('not_found', 'mismatch')
        )):
            return previous
        if key not in self.inflight:
            self.inflight[key] = asyncio.create_task(self.request(provider, provider_id, language))
        return await self.inflight[key]

    async def request(self, provider, provider_id, language):
        try:
            if provider.name == 'tmdb':
                status, raw = await provider.get(f'/3/movie/{provider_id}', {
                    **self.tmdb_params, 'language': language, 'append_to_response': 'credits,external_ids',
                })
                record = normalize_tmdb(provider_id, language, raw) if status == 'ok' else None
            else:
                status, raw = await provider.get('/', {'apikey': self.omdb_key, 'i': provider_id, 'plot': 'full'})
                record = normalize_omdb(provider_id, raw) if status == 'ok' else None
        except ProviderPaused:
            return None
        except (TypeError, ValueError, AttributeError):
            status, record = 'error', None
        record = record or Metadata(provider.name, provider_id, language, status)
        self.pending[record.key] = record
        self.cached[record.key] = record
        self.refreshed.add(record.key)
        return record

    async def fetch_tmdb_movie(self, movie):
        if self.tmdb is None:
            return None
        provider_id = movie.resolved_tmdb_id or movie.tmdb_id
        record = await self.fetch(self.tmdb, str(provider_id), 'zh-CN') if provider_id else None
        if self.tmdb.paused:
            return None
        matched = record and record.status == 'ok' and (
            not movie.imdb_id or record.imdb_id == movie.imdb_id
            or (record.imdb_id is None and movie.resolved_tmdb_id is None)
        )
        resolved = None
        can_resolve = record is None or record.status in ('not_found', 'mismatch', 'ok')
        if not matched and movie.imdb_id and can_resolve:
            try:
                status, found = await self.tmdb.get(f'/3/find/{movie.imdb_id}', {
                    **self.tmdb_params, 'external_source': 'imdb_id', 'language': 'zh-CN',
                })
            except ProviderPaused:
                return None
            matches = found.get('movie_results')
            match = matches[0] if isinstance(matches, list) and len(matches) == 1 else None
            candidate = match.get('id') if isinstance(match, dict) else None
            if status == 'ok' and type(candidate) is int and candidate > 0:
                provider_id = candidate
                record = await self.fetch(self.tmdb, str(provider_id), 'zh-CN')
                matched = record and record.status == 'ok' and record.imdb_id == movie.imdb_id
                if matched and provider_id != movie.tmdb_id:
                    resolved = movie, provider_id
        if matched and record and (not record.title or not record.overview):
            await self.fetch(self.tmdb, str(provider_id), 'en-US')
        return resolved

    async def fetch_movie(self, movie, gate):
        async with gate:
            tasks = [self.fetch_tmdb_movie(movie)]
            if self.omdb and movie.imdb_id:
                tasks.append(self.fetch(self.omdb, movie.imdb_id, 'und'))
            results = await asyncio.gather(*tasks)
            return results[0]


async def fetch_live(config, args):
    tmdb_token = config.get('TMDB_READ_ACCESS_TOKEN') or config.get('TMDB_ACCESS_TOKEN')
    tmdb_key = config.get('TMDB_API_KEY')
    omdb_key = config.get('OMDB_API_KEY')
    tmdb_enabled = args.providers != 'omdb' and bool(tmdb_token or tmdb_key)
    omdb_enabled = args.providers != 'tmdb' and bool(omdb_key)
    if not tmdb_enabled and not omdb_enabled:
        raise ValueError('Set TMDB_READ_ACCESS_TOKEN or TMDB_API_KEY, or OMDB_API_KEY, in .env for the requested providers.')
    if args.providers == 'both' and not (tmdb_enabled and omdb_enabled):
        print(f'Only {"TMDB" if tmdb_enabled else "OMDb"} is configured; the other provider will be skipped.')
    async with AsyncExitStack() as stack:
        if tmdb_enabled:
            tmdb_client = await stack.enter_async_context(httpx.AsyncClient(
                base_url='https://api.themoviedb.org', timeout=15,
                headers={'Authorization': f'Bearer {tmdb_token}'} if tmdb_token else {},
            ))
            tmdb = Provider('tmdb', tmdb_client, args.tmdb_rps)
        else:
            tmdb = None
        if omdb_enabled:
            quota = DailyQuota(args.quota_file, omdb_key, args.omdb_daily_limit)
            omdb_client = await stack.enter_async_context(httpx.AsyncClient(base_url='https://www.omdbapi.com', timeout=15))
            omdb = Provider('omdb', omdb_client, args.omdb_rps, quota=quota)
        else:
            omdb = None
        tmdb_params = {'api_key': tmdb_key} if tmdb_key and not tmdb_token else {}
        providers = [provider for provider in (tmdb, omdb) if provider is not None]
        with connect(config, autocommit=True) as conn:
            acquire_import_lock(conn)
            movies = [CatalogMovie(*row) for row in conn.execute(f'''
                SELECT {CATALOG_COLUMNS} FROM lightgnn.movies AS movie
                LEFT JOIN lightgnn.movie_stats AS stats USING (movie_id)
                WHERE (%s = 'all' OR movie.item_idx IS NOT NULL)
                ORDER BY stats.train_popularity_score DESC NULLS LAST, movie.movie_id LIMIT %s
            ''', (args.scope, args.limit))]
            if not movies:
                raise ValueError('No movies in this scope; import the raw catalog and, for model scope, the training maps.')
            cached = {
                key: Metadata(*key, status, imdb, title, overview=overview)
                for provider, provider_id, lang, status, imdb, title, overview in conn.execute('''
                    SELECT provider, provider_movie_id, language, fetch_status, response_imdb_id, title, overview
                    FROM lightgnn.movie_metadata
                ''')
                for key in [(provider, provider_id, lang)]
            }
            run = MetadataRun(tmdb, omdb, tmdb_params, omdb_key, cached, args.retry_terminal)
            counts = Counter()
            gate = asyncio.Semaphore(args.concurrency)
            for start in range(0, len(movies), args.batch_size):
                if all(provider.paused for provider in providers):
                    break
                batch = movies[start:start + args.batch_size]
                results = await asyncio.gather(*(run.fetch_movie(movie, gate) for movie in batch))
                records = list(run.pending.values())
                persist(conn, records, [result for result in results if result is not None])
                counts.update((record.provider, record.status) for record in records)
                run.pending.clear()
                run.inflight.clear()
                print(f'Checked {start + len(batch):,}/{len(movies):,} movies; {sum(counts.values()):,} records fetched.', flush=True)
        for (provider, status), count in sorted(counts.items()):
            print(f'{provider} {status}: {count:,}')
        for provider in providers:
            print(f'{provider.name} HTTP attempts: {provider.requests:,}')
            if provider.paused:
                print(f'{provider.name} paused: {provider.paused}. Committed batches can be resumed.')
        if any(provider.paused for provider in providers) or any(status == 'error' for _, status in counts):
            return 2
    return 0


def main():
    args_parser = parser('Import a metadata demo report or fetch TMDB and OMDb metadata.')
    source = args_parser.add_mutually_exclusive_group(required=True)
    source.add_argument('--results-json', type=Path)
    source.add_argument('--fetch', action='store_true')
    args_parser.add_argument('--results-language', default='zh-CN', choices=('zh-CN', 'en-US'))
    args_parser.add_argument('--providers', choices=('both', 'tmdb', 'omdb'), default='both')
    args_parser.add_argument('--scope', choices=('model', 'all'), default='model')
    args_parser.add_argument('--limit', type=int)
    args_parser.add_argument('--batch-size', type=int, default=100)
    args_parser.add_argument('--concurrency', type=int, default=12)
    args_parser.add_argument('--tmdb-rps', type=float, default=20)
    args_parser.add_argument('--omdb-rps', type=float, default=10)
    args_parser.add_argument('--omdb-daily-limit', type=int, default=100_000)
    args_parser.add_argument('--quota-file', type=Path, default=ROOT / 'db' / '.cache' / 'metadata_quota.sqlite3')
    args_parser.add_argument('--retry-terminal', action='store_true', help='Retry provider not_found and mismatch results')
    args = args_parser.parse_args()
    if not (0 < args.tmdb_rps <= 40 and 0 < args.omdb_rps < float('inf') and 1 <= args.omdb_daily_limit <= 100_000):
        args_parser.error('Use 0 < --tmdb-rps <= 40, positive --omdb-rps and 1 <= --omdb-daily-limit <= 100000.')
    if args.batch_size < 1 or args.concurrency < 1 or (args.limit is not None and args.limit < 1):
        args_parser.error('Batch size, concurrency and limit must be positive.')
    config = settings(args.env_file)
    if args.results_json:
        load_results(config, args.results_json, args.results_language)
        return 0
    return asyncio.run(fetch_live(config, args))


if __name__ == '__main__':
    raise SystemExit(main())
