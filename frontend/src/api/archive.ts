import type { Me, Movie } from './types'

export interface ArchiveFilm {
  movie_id: number
  title: string
  release_year: number | null
  poster_url: string | null
  alternate_poster_url: string | null
}

export interface GenreTaste {
  genre: string
  movie_count: number
  avg_rating: number | null
  favorite_count: number
  disliked_count: number
}

export interface PersonTaste {
  name: string
  movie_count: number
  representative_movies: ArchiveFilm[]
}

export interface ArchiveDwellFilm {
  movie: ArchiveFilm
  dwell_seconds: number
  view_count: number
  watched: boolean
}

export type ArchiveFacet = { kind: 'genre' | 'director' | 'actor' | 'month' | 'runtime'; value: string; label: string }
  | { kind: 'decade'; value: number; label: string }

export interface TasteProfile {
  context: Me
  is_cold_start: boolean
  persona_card: {
    archetype_title: string
    archetype_subtitle: string
    badges: string[]
    mainstream_index: number
    niche_index: number
    strictness_index: number
    genre_diversity: number
    vintage_index: number
  }
  overview: {
    movie_count: number
    watched_count: number
    rating_count: number
    view_count: number
    avg_rating: number | null
    first_activity_at: string | null
    last_activity_at: string | null
    first_release_year: number | null
    last_release_year: number | null
  }
  genre_preferences: GenreTaste[]
  decade_distribution: Record<string, number>
  runtime_buckets: Record<string, number>
  top_directors: PersonTaste[]
  top_actors: PersonTaste[]
  activity_timeline: { month: string; preference_count: number; view_count: number }[]
  unrated_high_dwell: ArchiveDwellFilm[]
  highlights: (ArchiveFilm & { rating: number | null; is_favorite: boolean })[]
}

export type TimelineFilter = 'all' | 'favorites' | 'negative' | 'views' | 'hidden'

export interface TimelineEntry {
  movie: Movie
  kind: 'view' | 'interaction'
  view_id: number | null
  event_at: string
  rating: number | null
  watched_at: string | null
  is_favorite: boolean
  is_disliked: boolean
  has_override: boolean
  override_rating: number | null
  is_hidden: boolean
  dwell_seconds: number | null
  view_count: number
}
