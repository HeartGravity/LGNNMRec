export interface Page<T> {
  items: T[]
  page: number
  page_size: number
  total: number
}

export interface Movie {
  movie_id: number
  item_idx: number | null
  title: string
  original_title: string
  movielens_title: string
  title_zh?: string | null
  title_en?: string | null
  release_year: number | null
  genres: string[]
  poster_url: string | null
  alternate_poster_url: string | null
  ml_rating_count: number
  ml_avg_rating: number | null
  popularity_score: number
  runtime_minutes: number | null
  directors: string[]
  tmdb_rating: number | null
  backdrop_path: string | null
}

export interface TrendingMovie extends Movie {
  overview: string | null
}

export interface CatalogMovie extends Movie {
  combined_rating: number | null
}

export interface MovieDetail extends Movie {
  overview: string | null
  release_date: string | null
  cast_names: string[]
}

export interface SimilarMovies {
  model_key: string | null
  source: 'model' | 'genre_fallback'
  items: { movie: Movie; similarity_score: number }[]
}

export interface Profile {
  app_user_id: number
  account_type: 'registered' | 'guest'
  display_name: string
  email: string | null
  preferred_genres: string[]
  onboarding_completed: boolean
}

export interface Persona {
  app_user_id: number
  display_name: string
  persona_tag: string | null
  persona_desc: string | null
  movielens_user_id: number
  user_idx: number
}

export interface PersonaPreview extends Persona {
  history_summary: {
    rating_count: number
    avg_rating: number | null
    first_rated_at: string | null
    last_rated_at: string | null
  }
}

export interface Me {
  user: Profile
  persona: Persona | null
}

export interface SessionResponse extends Me {
  access_token: string
  token_type: 'bearer'
  expires_at: string
}

export interface PreferenceInput {
  rating: number | null
  is_favorite: boolean
  is_disliked: boolean
  watched: boolean
  is_hidden: boolean
}

export interface Preference {
  movie_id: number
  rating: number | null
  is_favorite: boolean
  is_disliked: boolean
  watched_at: string | null
  is_hidden: boolean
  updated_at: string | null
}

export interface PreferenceDetail extends Preference {
  baseline_rating: number | null
}

export interface ViewEntry {
  view_id: number
  movie: Movie
  viewed_at: string
}

export interface InteractionEntry {
  movie: Movie
  activity_at: string
  watched_at: string | null
  rating: number | null
  is_favorite: boolean
  is_disliked: boolean
}

export interface Recommendation {
  strategy: 'dataset' | 'cold_start_graph' | 'popular'
  model_key: string | null
  seed_count: number
  inference_ms?: number | null
  items: { rank: number; score: number; movie: Movie; hit?: boolean | null }[]
  test_evaluation?: {
    split: 'test'
    source_file: 'tstMat.pkl'
    cutoff: number
    evaluated_items: number
    relevant_count: number
    hits: number
    hit_at_k: boolean | null
  } | null
}

export interface ModelSummary {
  model_key: string
  display_name: string
  stage: 'teacher' | 'mid_teacher' | 'student'
  gnn_layer: number
  is_online_enabled: boolean
  is_default: boolean
  disk_fp16_mb: number | null
  mobile_item_sparse_mb?: number | null
  prn_step: number | null
  version_line: string
}

