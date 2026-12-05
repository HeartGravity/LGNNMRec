from collections import Counter, defaultdict
from datetime import UTC
from statistics import fmean
from typing import Annotated

from fastapi import APIRouter, Query, Request

from ..core.authentication import CurrentSession
from ..core.database import Database
from ..repositories.profile import taste_movies
from ..schemas.accounts import Me
from ..schemas.profile import (
    RUNTIME_RANGES, ActivityMonth, CompactMovie, DwellMovie, GenreTaste, HighlightMovie, PersonTaste, TasteCard, TasteOverview, TasteProfile,
)
from .auth import load_persona


router = APIRouter(prefix="/me/profile", tags=["current session"])
ProfileLimit = Annotated[int, Query(ge=1, le=20)]


def people_summary(movies: list[dict], field: str, limit: int) -> list[PersonTaste]:
    credits = defaultdict(list)
    for movie in movies:
        for name in set(movie[field]):
            if name and name.strip():
                credits[name].append(movie)
    result = []
    for name, films in sorted(credits.items(), key=lambda item: (-len(item[1]), item[0]))[:limit]:
        examples = sorted(films, key=lambda m: (-bool(m["is_favorite"]), -(m["rating"] or 0), m["movie_id"]))
        result.append(PersonTaste(
            name=name, movie_count=len(films),
            representative_movies=[CompactMovie.model_validate(m) for m in examples[:3]],
        ))
    return result


def taste_summary(
    context: Me, movies: list[dict], catalog_avg: float | None, top_people: int, top_unrated: int,
) -> TasteProfile:
    genres = defaultdict(list)
    decades = Counter()
    runtimes = Counter()
    visits_by_month = Counter()
    preferences_by_month = Counter()
    years = []
    ratings = []
    for movie in movies:
        for genre in set(movie["genres"]):
            if genre and genre != "(no genres listed)":
                genres[genre].append(movie)
        year = movie["release_year"]
        if year is not None:
            years.append(year)
            decades[year // 10 * 10] += 1
        minutes = movie["runtime_minutes"]
        if minutes is not None:
            bucket = next(label for label, (_, upper) in RUNTIME_RANGES.items() if upper is None or minutes <= upper)
            runtimes[bucket] += 1
        if movie["rating"] is not None:
            ratings.append(float(movie["rating"]))
        if movie["activity_at"] is not None:
            preferences_by_month[movie["activity_at"].astimezone(UTC).strftime("%Y-%m")] += 1
        visits_by_month.update(movie["view_months"] or {})

    average = fmean(ratings) if ratings else None
    count = len(movies)
    profile_genres = []
    for genre, films in sorted(genres.items(), key=lambda item: (-len(item[1]), item[0])):
        scores = [float(m["rating"]) for m in films if m["rating"] is not None]
        profile_genres.append(GenreTaste(
            genre=genre, movie_count=len(films), avg_rating=fmean(scores) if scores else None,
            favorite_count=sum(bool(m["is_favorite"]) for m in films),
            disliked_count=sum(bool(m["is_disliked"]) for m in films),
        ))
    assignments = sum(len(films) for films in genres.values())
    diversity = 1 - sum((len(films) / assignments) ** 2 for films in genres.values()) if assignments else 0
    vintage = sum(year < 2000 for year in years) / len(years) if years else 0
    mainstream = sum(m["ml_rating_count"] >= 1000 for m in movies) / count if count else 0
    niche = sum(m["ml_rating_count"] < 100 for m in movies) / count if count else 0
    strictness = (5 - average) / 4.5 if average is not None else 0
    traits = [(vintage >= .6, "经典回望者"), (strictness >= .6, "严选影评人"),
              (diversity >= .75, "多题材探索者"), (mainstream >= .6, "热门片鉴赏者")]
    badges = [label for matches, label in traits if matches]
    title = badges[0] if badges else ("电影探索者" if count else "初识银幕")
    subtitle = f"已探索 {count} 部电影，留下 {len(ratings)} 次评分。" if count else "浏览或评价电影后生成口味画像。"
    dwell = sorted((m for m in movies if m["rating"] is None and not m["is_disliked"] and m["dwell"] > 0),
                   key=lambda m: (-m["dwell"], m["movie_id"]))
    highlights = sorted(
        (m for m in movies if not m["is_disliked"] and (m["is_favorite"] or (m["rating"] or 0) >= 4)),
        key=lambda m: (-bool(m["is_favorite"]), -(m["rating"] or 0), m["movie_id"]),
    )
    stars = Counter(ratings)
    return TasteProfile(
        context=context, is_cold_start=not count,
        persona_card=TasteCard(
            archetype_title=title, archetype_subtitle=subtitle, badges=badges, mainstream_index=mainstream,
            niche_index=niche, strictness_index=strictness, genre_diversity=diversity, vintage_index=vintage,
        ),
        overview=TasteOverview(
            movie_count=count, interaction_count=preferences_by_month.total() + visits_by_month.total(),
            preference_count=preferences_by_month.total(), rating_count=len(ratings),
            favorite_count=sum(bool(m["is_favorite"]) for m in movies),
            disliked_count=sum(bool(m["is_disliked"]) for m in movies),
            watched_count=sum(m["watched_at"] is not None for m in movies),
            view_count=visits_by_month.total(), dwell_seconds=sum(m["dwell"] for m in movies),
            avg_rating=average, catalog_avg_rating=catalog_avg,
            rating_delta=average - catalog_avg if average is not None and catalog_avg is not None else None,
            star_distribution={str(i / 2): stars[i / 2] for i in range(1, 11)} if ratings else {},
            first_activity_at=min((m["first_at"] for m in movies), default=None),
            last_activity_at=max((m["last_at"] for m in movies), default=None),
            first_release_year=min(years, default=None), last_release_year=max(years, default=None),
        ),
        genre_preferences=profile_genres, decade_distribution=dict(sorted(decades.items())),
        runtime_buckets={label: runtimes[label] for label in RUNTIME_RANGES} if count else {},
        top_directors=people_summary(movies, "directors", top_people),
        top_actors=people_summary(movies, "cast_names", top_people),
        activity_timeline=[
            ActivityMonth(month=m, preference_count=preferences_by_month[m], view_count=visits_by_month[m])
            for m in sorted(preferences_by_month.keys() | visits_by_month.keys())
        ],
        unrated_high_dwell=[
            DwellMovie(movie=CompactMovie.model_validate(m), dwell_seconds=m["dwell"], view_count=m["visits"], watched=m["watched_at"] is not None)
            for m in dwell[:top_unrated]
        ],
        highlights=[HighlightMovie.model_validate(movie) for movie in highlights[:4]],
    )


@router.get("/taste")
def taste_profile(
    request: Request, conn: Database, session: CurrentSession,
    top_people: ProfileLimit = 8, top_unrated: ProfileLimit = 8,
) -> TasteProfile:
    context = Me(user=session.user, persona=load_persona(conn, session.persona_id))
    movies = taste_movies(conn, session.user.app_user_id, session.persona_id)
    reference = request.app.state.catalog_rating_mean.get(conn) if movies else None
    return taste_summary(context, movies, reference, top_people, top_unrated)
