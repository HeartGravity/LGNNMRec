import type { DailyResult, Mood } from '../api/daily'

export interface RunInput {
  movie_id: number
  title: string
}

export interface RunContext {
  mood: Mood
  fallback_genres: string[]
  anchors: RunInput[]
  history: RunInput[]
  indexed_user: boolean
  excluded_count: number
  comparable: boolean
}

export interface RunScore {
  candidate_rank: number
  rank_prior: number
  genre_bonus: number
  era_bonus: number
  runtime_bonus: number
  exploration_adjustment: number
  anchor_bonus: number
  rerank_score: number
  popular_reserve: boolean
}

export interface RunAnalysis {
  context: RunContext
  model: { key: string; artifact_sha256: string; layers: number; embedding_dim: number; aggregation: 'sum' | 'mean'; residual: boolean } | null
  model_state: 'warm' | 'loaded' | 'waited' | null
  fallback: 'no_seeds' | 'empty_model_result' | null
  timings: Record<'context_ms' | 'preparation_ms' | 'artifact_load_ms' | 'propagation_ms' | 'inference_ms' | 'candidate_lookup_ms' | 'rerank_ms' | 'execution_ms', number | null> & { output_ms?: number | null }
  layers: { layer: number; elapsed_ms: number; vector_norm: number }[]
  result: DailyResult
  candidates: { movie_id: number; score: number }[]
  scores: Record<string, RunScore>
}

export interface RunDetail extends RunAnalysis {
  run_id: string
  created_at: string
}

export interface RunList {
  items: { run_id: string; created_at: string; strategy: DailyResult['strategy']; model_key: string | null; candidate_count: number; execution_ms: number }[]
  total: number
  page: number
  page_size: number
}

export const strategyLabels = { dataset: 'MovieLens 用户', cold_start_graph: '种子影片图推理', popular: '热门回退' }
export const modelStates = { warm: '复用缓存模型', loaded: '本次冷加载', waited: '等待缓存模型' }
export const formatRunTime = (value: string) => new Intl.DateTimeFormat('zh-CN', {
  month: '2-digit', day: '2-digit', hour: '2-digit', minute: '2-digit', second: '2-digit', hour12: false, timeZone: 'Asia/Shanghai',
}).format(new Date(value))
export const duration = (value: number | null | undefined) => value == null ? '未发生' : `${value.toFixed(2)} ms`
export const runModelLabel = (run: RunAnalysis) => run.model?.key ?? 'MovieLens 精选'
