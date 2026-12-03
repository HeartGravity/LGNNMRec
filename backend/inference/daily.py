from math import log1p

from ..schemas.recommendations import ERAS, RUNTIMES, DailyMood, DailyMovie, RelatedMovie
from .engine import PreparedModel


RATING_COUNT_SCALE = log1p(50_000)


def in_range(value: int | None, bounds: tuple[int | None, int | None] | None) -> bool:
    if bounds is None or value is None:
        return False
    low, high = bounds
    return (low is None or value >= low) and (high is None or value <= high)


def rerank_daily(
    candidates: list[tuple[dict, float]], mood: DailyMood, limit: int,
    model: PreparedModel | None = None, anchors: list[dict] | None = None, history: list[dict] | None = None,
) -> list[DailyMovie]:
    anchors = anchors or []
    history = history or []
    anchor_ids = {movie["item_idx"] for movie in anchors}
    references = anchors + [item for item in history if item["item_idx"] not in anchor_ids]
    affinities = None
    if model and references and candidates:
        affinities = model.item_cosines(
            [movie["item_idx"] for movie, _ in candidates], [movie["item_idx"] for movie in references],
        )
    has_genres = bool(mood.genres)
    era = ERAS.get(mood.era)
    runtime = RUNTIMES.get(mood.runtime)
    exploration = (mood.exploration - 50) / 50
    scored = []
    for index, (movie, score) in enumerate(candidates):
        genres = list(dict.fromkeys(genre for genre in mood.genres if genre in movie["genres"]))
        era_match = in_range(movie["release_year"], era)
        runtime_match = in_range(movie["runtime_minutes"], runtime)
        exact = (not has_genres or bool(genres)) and (era is None or era_match) and (runtime is None or runtime_match)
        popularity = min(1, log1p(movie["ml_rating_count"]) / RATING_COUNT_SCALE)
        # Ranks normalize uncalibrated score ranges across models. Explicit intent adds soft bonuses.
        tuned = 1 - index / len(candidates) + .34 * bool(genres) + .19 * era_match + .19 * runtime_match
        tuned += .22 * exploration * (1 - 2 * popularity)
        if affinities is not None and anchors:
            tuned += .22 * max(0.0, float(affinities[index, :len(anchors)].max()))
        scored.append((tuned, index, exact, genres, era_match, runtime_match))

    matching = [point for point in scored if point[2]]
    if len(matching) < limit and (has_genres or era or runtime):
        # Keep the original model order for seats that strict matches cannot fill.
        ordered = sorted(matching, reverse=True, key=lambda row: row[0]) + [point for point in scored if not point[2]]
    else:
        ordered = sorted(scored, reverse=True, key=lambda row: row[0])

    result = []
    for rank, (_, index, exact, genres, era_match, runtime_match) in enumerate(ordered[:limit], 1):
        movie, original_score = candidates[index]
        related = None
        if affinities is not None:
            nearest = int(affinities[index].argmax())
            similarity = float(affinities[index, nearest])
            if similarity > 0:
                reference = references[nearest]
                related = RelatedMovie(
                    movie_id=reference["movie_id"], title=reference["title"], similarity=similarity,
                    source="anchor" if nearest < len(anchors) else "history",
                )
        result.append(DailyMovie(
            rank=rank, score=original_score, movie=movie, matched_genres=genres, matched_era=era_match,
            matched_runtime=runtime_match, baseline_fill=not exact, related=related,
        ))
    return result
