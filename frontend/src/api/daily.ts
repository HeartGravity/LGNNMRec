import type { Movie, Recommendation } from './types'

export const eras = [
  { value: 'classic', title: '胶片黄金期', detail: '1990 年前', chip: '90 年前' },
  { value: 'millennium', title: '千禧经典', detail: '1990–2005', chip: '1990–2005' },
  { value: 'modern', title: '现代佳作', detail: '2006 年起', chip: '2006 年起' },
  { value: 'any', title: '不限', detail: '每个年代', chip: '' },
] as const
export const runtimes = [
  { value: 'short', title: '短小精悍', detail: '≤95 分钟', chip: '≤95 分钟' },
  { value: 'standard', title: '标准院线', detail: '96–130 分钟', chip: '96–130 分钟' },
  { value: 'epic', title: '沉浸史诗', detail: '>130 分钟', chip: '>130 分钟' },
  { value: 'any', title: '不限', detail: '任意片长', chip: '' },
] as const

export interface Mood {
  genres: string[]
  era: typeof eras[number]['value']
  runtime: typeof runtimes[number]['value']
  exploration: number
}
export interface DailySelection extends Mood {
  anchors: Pick<Movie, 'movie_id' | 'title'>[]
  moodIds?: string[]
  manualGenres?: string[]
}
export interface TuningPreview {
  matched_count: number
  interaction_count: number
  candidates: Movie[]
  next_batch: number | null
}
export type DailyMovie = Recommendation['items'][number] & {
  overview?: string | null
  matched_genres: string[]
  matched_era: boolean
  matched_runtime: boolean
  baseline_fill: boolean
  related: { movie_id: number; title: string; similarity: number; source: 'anchor' | 'history' } | null
}
export type DailyResult = Omit<Recommendation, 'items'> & {
  run_id?: string | null
  items: DailyMovie[]
  reserve: DailyMovie | null
  candidate_count: number
  rerank_ms: number
}

export const runChannel = 'lightgnn-recommendation-runs'

export function notifyRunSaved() {
  if (typeof BroadcastChannel === 'undefined') return
  const channel = new BroadcastChannel(runChannel)
  channel.postMessage('saved')
  channel.close()
}

export const defaultSelection = (): DailySelection => ({ genres: [], era: 'any', runtime: 'any', exploration: 50, anchors: [] })
export function moodOf({ genres, era, runtime, exploration }: DailySelection): Mood {
  return { genres, era, runtime, exploration }
}
