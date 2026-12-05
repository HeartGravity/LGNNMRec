from math import log1p

from ..schemas.recommendations import ERAS, RUNTIMES, DailyMood, DailyMovie, DailyScore, RelatedMovie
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
    *, evidence: dict[int, DailyScore] | None = None, candidate_offset: int = 0,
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
        rank_prior = 1 - index / len(candidates)
        genre_bonus, era_bonus, runtime_bonus = .34 * bool(genres), .19 * era_match, .19 * runtime_match
        exploration_adjustment = .22 * exploration * (1 - 2 * popularity)
        anchor_bonus = .22 * max(0.0, float(affinities[index, :len(anchors)].max())) if affinities is not None and anchors else 0.0
        tuned = rank_prior + genre_bonus + era_bonus + runtime_bonus + exploration_adjustment + anchor_bonus
        scored.append((tuned, index, exact, genres, era_match, runtime_match,
                       (rank_prior, genre_bonus, era_bonus, runtime_bonus, exploration_adjustment, anchor_bonus)))

    matching = [point for point in scored if point[2]]
    if len(matching) < limit and (has_genres or era or runtime):
        # Keep the original model order for seats that strict matches cannot fill.
        ordered = sorted(matching, reverse=True, key=lambda row: row[0]) + [point for point in scored if not point[2]]
    else:
        ordered = sorted(scored, reverse=True, key=lambda row: row[0])

    result = []
    for rank, (tuned, index, exact, genres, era_match, runtime_match, terms) in enumerate(ordered[:limit], 1):
        movie, original_score = candidates[index]
        if evidence is not None:
            prior, genre_bonus, era_bonus, runtime_bonus, exploration_adjustment, anchor_bonus = terms
            evidence[movie['movie_id']] = DailyScore(
                candidate_rank=candidate_offset + index + 1, rank_prior=prior, genre_bonus=genre_bonus,
                era_bonus=era_bonus, runtime_bonus=runtime_bonus, exploration_adjustment=exploration_adjustment,
                anchor_bonus=anchor_bonus, rerank_score=tuned, popular_reserve=candidate_offset > 0,
            )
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
