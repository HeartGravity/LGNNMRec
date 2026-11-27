import asyncio
import hashlib
import re
import sqlite3
import time
from contextlib import closing
from dataclasses import dataclass, field
from datetime import date, datetime, timezone
from email.utils import parsedate_to_datetime

import httpx


@dataclass
class Metadata:
    provider: str
    provider_id: str
    language: str
    status: str = 'ok'
    imdb_id: str | None = None
    title: str | None = None
    original_title: str | None = None
    overview: str | None = None
    release_date: date | None = None
    runtime: int | None = None
    directors: list[str] = field(default_factory=list)
    cast: list[str] = field(default_factory=list)
    tmdb_rating: float | None = None
    vote_count: int | None = None
    poster_path: str | None = None
    backdrop_path: str | None = None
    poster_url: str | None = None
    fetched_at: datetime = field(default_factory=lambda: datetime.now(timezone.utc))
    payload: dict | None = None

    @property
    def key(self):
        return self.provider, self.provider_id, self.language


def clean(value):
    if isinstance(value, str) and value.strip().lower() not in ('', 'n/a', 'null', 'none'):
        return value.strip()
    return None


def imdb_id(value):
    value = clean(value)
    return value if value and re.fullmatch(r'tt[0-9]+', value) else None


def release_date(value):
    if value := clean(value):
        for fmt in ('%Y-%m-%d', '%d %b %Y'):
            try:
                return datetime.strptime(value, fmt).date()
            except ValueError:
                pass
    return None


def poster_url(value):
    value = clean(value)
    return value if value and value.startswith(('https://', 'http://')) else None


def names(value):
    return [name.strip() for name in (clean(value) or '').split(',') if name.strip()]


def image_path(value):
    value = clean(value)
    return value if value and re.fullmatch(r'/[A-Za-z0-9._-]+', value) else None


def normalize_tmdb(provider_id, language, raw):
    if str(raw.get('id')) != provider_id:
        return Metadata('tmdb', provider_id, language, 'mismatch')
    credits = raw.get('credits') or {}
    path = image_path(raw.get('poster_path'))
    if path is None:
        posters = (raw.get('images') or {}).get('posters') or []
        path = next((path for image in posters if (path := image_path(image.get('file_path')))), None)
    score = raw.get('vote_average')
    votes = raw.get('vote_count')
    runtime = raw.get('runtime')
    identity = imdb_id(raw.get('imdb_id')) or imdb_id((raw.get('external_ids') or {}).get('imdb_id'))
    return Metadata(
        'tmdb', provider_id, language, imdb_id=identity,
        title=clean(raw.get('title')), original_title=clean(raw.get('original_title')),
        overview=clean(raw.get('overview')), release_date=release_date(raw.get('release_date')),
        runtime=runtime if type(runtime) is int and 0 <= runtime <= 32767 else None,
        directors=[name for row in credits.get('crew', []) if row.get('job') == 'Director'
                   and (name := clean(row.get('name')))],
        cast=[name for row in credits.get('cast', [])[:10] if (name := clean(row.get('name')))],
        tmdb_rating=score if isinstance(score, (int, float)) and 0 <= score <= 10 else None,
        vote_count=votes if type(votes) is int and 0 <= votes <= 2**31 - 1 else None,
        poster_path=path, backdrop_path=image_path(raw.get('backdrop_path')),
        poster_url=f'https://image.tmdb.org/t/p/w500{path}' if path else None,
        payload={key: raw[key] for key in ('id', 'genres', 'original_language', 'tagline', 'videos') if key in raw},
    )


def normalize_omdb(provider_id, raw):
    if imdb_id(raw.get('imdbID')) != provider_id:
        return Metadata('omdb', provider_id, 'und', 'mismatch')
    minutes = re.fullmatch(r'([0-9]{1,4})\s*min', clean(raw.get('Runtime')) or '')
    return Metadata(
        'omdb', provider_id, 'und', imdb_id=provider_id,
        title=clean(raw.get('Title')), overview=clean(raw.get('Plot')),
        release_date=release_date(raw.get('Released')), runtime=int(minutes[1]) if minutes else None,
        directors=names(raw.get('Director')), cast=names(raw.get('Actors')), poster_url=poster_url(raw.get('Poster')),
        payload={key: raw[key] for key in ('imdbID', 'Year', 'Genre', 'Rated', 'Ratings', 'imdbRating', 'imdbVotes') if key in raw},
    )


class ProviderPaused(Exception):
    pass


class DailyQuota:
    def __init__(self, path, key, limit):
        self.path = path
        self.credential = hashlib.sha256(key.encode()).hexdigest()
        self.limit = limit
        path.parent.mkdir(parents=True, exist_ok=True)
        with closing(sqlite3.connect(path, timeout=10)) as db, db:
            db.execute('''CREATE TABLE IF NOT EXISTS omdb_quota (
                day text, credential text, requests integer NOT NULL, PRIMARY KEY (day, credential)
            )''')

    def reserve(self):
        today = datetime.now(timezone.utc).date().isoformat()
        with closing(sqlite3.connect(self.path, timeout=10)) as db, db:
            row = db.execute('''
                INSERT INTO omdb_quota VALUES (?, ?, 1)
                ON CONFLICT (day, credential) DO UPDATE SET requests = requests + 1
                WHERE requests < ? RETURNING requests
            ''', (today, self.credential, self.limit)).fetchone()
        return row is not None


def retry_after(header, default):
    if header is not None:
        try:
            return max(0, float(header)) if header.isdigit() else max(
                0, (parsedate_to_datetime(header) - datetime.now(timezone.utc)).total_seconds()
            )
        except (TypeError, ValueError, OverflowError):
            pass
    return default


class Provider:
    def __init__(self, name, client, rps, *, quota=None):
        self.name = name
        self.client = client
        self.interval = 1 / rps
        self.quota = quota
        self.lock = asyncio.Lock()
        self.next_at = 0.0
        self.paused = None
        self.requests = 0

    async def pace(self):
        async with self.lock:
            while (delay := self.next_at - time.monotonic()) > 0 and self.paused is None:
                await asyncio.sleep(delay)
            if self.paused:
                raise ProviderPaused(self.paused)
            if self.quota is not None and not self.quota.reserve():
                self.paused = 'local OMDb daily quota reached'
                raise ProviderPaused(self.paused)
            self.next_at = time.monotonic() + self.interval
            self.requests += 1

    async def get(self, path, params):
        for attempt in range(4):
            await self.pace()
            response = None
            try:
                response = await self.client.get(path, params=params)
            except httpx.RequestError:
                pass  # Never expose request URLs, which can contain OMDb credentials.
            if response is not None:
                code = response.status_code
                if code in (401, 403):
                    self.paused = f'{self.name} credentials rejected ({code})'
                    raise ProviderPaused(self.paused)
                if code == 404:
                    return 'not_found', {}
                if code == 200:
                    try:
                        raw = response.json()
                    except ValueError:
                        raw = None
                    if isinstance(raw, dict):
                        return self.result(raw)
                elif code != 429 and code < 500:
                    return 'error', {}

            delay = retry_after(response.headers.get('Retry-After') if response is not None else None, 2 ** attempt)
            if response is not None and response.status_code == 429:
                if delay > 60:
                    self.paused = f'{self.name} requested a retry after {delay:.0f}s'
                    raise ProviderPaused(self.paused)
                self.next_at = max(self.next_at, time.monotonic() + delay)
            if attempt < 3:
                await asyncio.sleep(min(delay, 60))
        return 'error', {}

    def result(self, raw):
        if self.name == 'omdb' and raw.get('Response') != 'True':
            error = str(raw.get('Error', '')).lower()
            if any(part in error for part in ('limit', 'invalid api key', 'no api key')):
                self.paused = 'OMDb rejected the credential or reached its quota'
                raise ProviderPaused(self.paused)
            return ('not_found' if 'not found' in error else 'error'), {}
        if self.name == 'tmdb' and raw.get('success') is False:
            return ('not_found' if raw.get('status_code') in (6, 34) else 'error'), {}
        return 'ok', raw
