import type { ModelSummary, Movie, Page } from '../api/types'

export type Split = 'valid' | 'test'
export type Cutoff = 20 | 40

export interface DataSplit {
  split: Split
  source_file: string
  purpose: 'retrospective_holdout' | 'checkpoint_selection'
}

export interface Accuracy {
  k: number
  recall: number | null
  ndcg: number | null
}

export interface EvaluationRun {
  run_id: string
  device_name: string
  created_at: string
  cohort: { mode: 'full' | 'sample'; users: number; eligible_users: number; seed: number | null }
  model_keys: string[]
}

export interface RunHistory {
  data_split: DataSplit
  runs: EvaluationRun[]
}

export interface RuntimeModel extends ModelSummary {
  emb_preserve_ratio: number
  edge_preserve_ratio: number
  is_loaded: boolean
  artifact_load_ms: number | null
  propagation_ms: number | null
}

export interface EvaluationModel {
  model: RuntimeModel
  embedding_entries: number | null
  retained_embedding_entries: number | null
  retained_edge_entries: number | null
  original_edges: number | null
  estimated_spmm_gflops: number | null
  fp16_bytes: number | null
  fp16_reduction_vs_teacher: number | null
  fp16_export_parity_jaccard_at_20: number | null
  checkpoint_selection_at_20: Accuracy | null
  offline: {
    quality: Accuracy[]
    artifact_load_ms: number
    propagation_ms: number
    cold_load_ms: number | null
    peak_process_rss_mib: number | null
    ranking: { top_k: number; samples: number; p50_ms: number; p95_ms: number }
  } | null
}

export interface EvaluationDashboard {
  data_split: DataSplit
  run: EvaluationRun | null
  teacher_model_key: string | null
  models: EvaluationModel[]
}

export interface RankedItem {
  rank: number
  score: number
  movie: Movie
  hit: boolean | null
}

export interface ComparisonModel {
  model_key: string
  inference_ms: number
  preparation_ms: number
  was_cached: boolean
  metrics: (Accuracy & { hits: number })[]
  genre_counts: Record<string, number>
  items: RankedItem[]
}

export interface Comparison {
  user_id: number
  user_idx: number
  top_k: number
  data_split: DataSplit
  relevant_count: number
  models: ComparisonModel[]
  overlaps: {
    left_model_key: string
    right_model_key: string
    intersection_count: number
    union_count: number
    jaccard: number | null
    shared_movie_ids: number[]
  }[]
}

export type CurveLine = 'v1_no_ureg' | 'v2_full_lightgnn'
export interface CurvePoint {
  model_key: string
  is_online_enabled: boolean
  prn_step: number | null
  recall20: number | null
  ndcg20: number | null
  edge_preserve_ratio: number | null
  emb_preserve_ratio: number | null
  target_edge_ratio: number | null
  target_emb_ratio: number | null
  recall_vs_teacher_pct: number | null
  disk_fp16_mib: number | null
  disk_fp32_mib: number | null
  mobile_sparse_mib: number | null
}
export interface EvaluationCurves {
  source: 'pareto_json' | 'training_csv' | 'registry_fallback'
  metric_split: DataSplit
  baselines: { teacher: CurvePoint | null; mid_teacher: CurvePoint | null }
  series: Partial<Record<CurveLine, CurvePoint[]>>
}
export type BenchmarkSource = 'server_offline' | 'server_realtime' | 'mobile_edge'
export interface BenchmarkLog {
  log_id: number
  model_key: string
  source: BenchmarkSource
  device_name: string
  created_at: string
  protocol: string | null
  split: Split | null
  inference_latency_ms: number
  cold_load_ms: number | null
  peak_rss_mb: number | null
  top20_jaccard: number | null
  ranking: { top_k: number; samples: number; p50_ms: number; p95_ms: number } | null
}
export interface BenchmarkLogs extends Page<BenchmarkLog> {
  devices: string[]
  protocols: string[]
}

export interface DatasetHistory extends Page<{ movie: Movie }> {
  user_id: number
  user_idx: number | null
}

export interface TrainingEdge {
  movie: Movie
  rating: number
  rated_at: string
  retained: boolean
  movie_to_user_weight: number
  user_to_movie_weight: number
}

export interface Explanation {
  model_key: string
  user_id: number
  user_idx: number
  embedding_dim: number
  train_interaction_count: number
  history_offset: number
  history_limit: number
  edges: TrainingEdge[]
  initial_embeddings: {
    kind: 'user' | 'movie'
    index: number
    movie_id: number | null
    title: string | null
    nonzero: number
    values: number[]
  }[]
}
