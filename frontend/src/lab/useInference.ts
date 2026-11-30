import { onBeforeUnmount, reactive, ref, shallowRef } from 'vue'
import { api, errorMessage } from '../api/client'
import { modelLabel, numberWithUnit } from './format'
import type { Comparison, ComparisonModel, Cutoff, DatasetHistory, DatasetRecommendation, Explanation, RuntimeModel, Split } from './types'

type UserQuery = { user_id: number } | { user_idx: number }
type PhaseState = 'pending' | 'running' | 'complete' | 'error'

const phases = [
  { key: 'history', title: '用户与训练历史' },
  { key: 'prepare', title: '模型与图传播' },
  { key: 'rank', title: '在线打分与排序' },
  { key: 'inspect', title: '图与嵌入解释' },
] as const

const newPhases = () => phases.map((phase) => ({ ...phase, state: 'pending' as PhaseState, detail: '', elapsed: null as number | null }))

async function loadRelevant(user: UserQuery, split: Split, signal: AbortSignal) {
  const pageSize = 100
  const getPage = (page: number) => api<DatasetHistory>('/dataset/users/ratings', {
    signal, params: { ...user, split, page, page_size: pageSize },
  })
  const first = await getPage(1)
  const rest = await Promise.all(Array.from({ length: Math.max(0, Math.ceil(first.total / pageSize) - 1) }, (_, index) => getPage(index + 2)))
  return new Set([first, ...rest].flatMap((page) => page.items.flatMap(({ movie }) => movie.item_idx == null ? [] : [movie.movie_id])))
}

function compareSingle(
  response: DatasetRecommendation, truth: Set<number>, history: { user_id: number; user_idx: number }, topK: Cutoff, split: Split,
): Comparison {
  const all = response.items.map((entry) => ({ ...entry, hit: truth.size ? truth.has(entry.movie.movie_id) : null }))
  const items = all.slice(0, topK)
  const genreCounts: Record<string, number> = {}
  for (const entry of items) {
    for (const genre of new Set(entry.movie.genres)) genreCounts[genre] = (genreCounts[genre] || 0) + 1
  }
  const metrics: ComparisonModel['metrics'] = ([20, 40] as const).map((k) => {
    const hits = all.slice(0, k).filter((entry) => entry.hit)
    const ideal = Array.from({ length: Math.min(truth.size, k) }, (_, index) => 1 / Math.log2(index + 2)).reduce((a, b) => a + b, 0)
    return {
      k, hits: hits.length, recall: truth.size ? hits.length / truth.size : null,
      ndcg: ideal ? hits.reduce((sum, entry) => sum + 1 / Math.log2(entry.rank + 1), 0) / ideal : null,
    }
  })
  return {
    user_id: history.user_id, user_idx: history.user_idx, top_k: topK, relevant_count: truth.size,
    data_split: {
      split, source_file: split === 'valid' ? 'valMat.pkl' : 'tstMat.pkl',
      purpose: split === 'valid' ? 'retrospective_holdout' : 'checkpoint_selection',
    },
    models: [{ model_key: response.model_key, inference_ms: response.inference_ms, items, metrics, genre_counts: genreCounts }], overlaps: [],
  }
}

async function prepareModel(key: string, signal: AbortSignal) {
  const path = `/models/${encodeURIComponent(key)}`
  const current = await api<RuntimeModel>(path, { signal })
  if (current.is_loaded) return { cached: true, model: current }
  return { cached: false, model: await api<RuntimeModel>(`${path}/load`, { method: 'POST', signal }) }
}

export function useInference() {
  const input = reactive({
    userField: 'user_idx' as 'user_id' | 'user_idx',
    userNumber: 0 as number | '',
    modelKey: '',
    comparisonKey: '',
    split: 'valid' as Split,
    topK: 20 as Cutoff,
  })
  const running = ref(false)
  const error = ref('')
  const explainError = ref('')
  const steps = ref(newPhases())
  const result = shallowRef<Comparison | null>(null)
  const explanation = shallowRef<Explanation | null>(null)
  let activeRequest: AbortController | undefined
  onBeforeUnmount(() => activeRequest?.abort())

  async function analyze() {
    if (running.value) return
    error.value = ''
    const userNumber = input.userNumber
    if (typeof userNumber !== 'number' || !Number.isInteger(userNumber)
      || userNumber < (input.userField === 'user_idx' ? 0 : 1) || userNumber > 2_147_483_647) {
      error.value = input.userField === 'user_idx' ? '请输入从 0 开始的整数模型索引。' : '请输入大于 0 的整数用户 ID。'
      return
    }
    if (!input.modelKey) {
      error.value = '请选择一个在线模型。'
      return
    }
    const user: UserQuery = input.userField === 'user_idx' ? { user_idx: userNumber } : { user_id: userNumber }
    const { modelKey, comparisonKey, split, topK } = input
    const keys = [modelKey, ...(comparisonKey && comparisonKey !== modelKey ? [comparisonKey] : [])]
    const controller = new AbortController()
    const { signal } = controller
    activeRequest = controller
    steps.value = newPhases()
    result.value = null
    explanation.value = null
    explainError.value = ''
    running.value = true

    async function stage<T>(index: number, request: () => Promise<T>, describe: (data: T) => string): Promise<T> {
      const step = steps.value[index]
      const start = performance.now()
      step.state = 'running'
      try {
        const data = await request()
        if (!signal.aborted) {
          step.state = 'complete'
          step.detail = describe(data)
          step.elapsed = performance.now() - start
        }
        return data
      } catch (cause) {
        if (!signal.aborted) step.state = 'error'
        throw cause
      }
    }

    try {
      const history = await stage(0, async () => {
        const history = await api<DatasetHistory>('/dataset/users/ratings', {
          signal, params: { ...user, split: 'train', page_size: 1 },
        })
        if (history.user_idx === null) throw new RangeError('该用户没有模型索引，请选择已映射的 MovieLens 用户。')
        return { user_id: history.user_id, user_idx: history.user_idx, total: history.total }
      }, (history) => `模型索引 ${history.user_idx} · 过滤 ${history.total} 部训练电影`)

      await stage(1, async () => {
        const prepared: Awaited<ReturnType<typeof prepareModel>>[] = []
        for (const key of keys) {
          prepared.push(await prepareModel(key, signal))
        }
        return prepared
      }, (models) => models.map(({ model, cached }) => (
        `${modelLabel(model)} ${cached ? '已驻留' : '已预热'} · 文件 ${numberWithUnit(model.artifact_load_ms, 'ms')} · 传播 ${numberWithUnit(model.propagation_ms, 'ms')}`
      )).join('\n'))

      result.value = await stage(2, async () => {
        if (keys.length > 1) {
          return api<Comparison>('/evaluation/compare', {
            signal, params: { ...user, model_key: keys, split, top_k: topK },
          })
        }
        const [single, truth] = await Promise.all([
          api<DatasetRecommendation>('/recommendations/dataset', { signal, params: { ...user, model_key: modelKey, top_k: 40 } }),
          loadRelevant(user, split, signal),
        ])
        return compareSingle(single, truth, history, topK, split)
      }, (data) => `${data.models.length} 个模型 · Top-${topK} · ${data.data_split.source_file} 命中标注`)

      try {
        explanation.value = await stage(3, () => api<Explanation>('/evaluation/explanation', {
          signal, params: { ...user, model_key: modelKey, history_limit: 30, top_k: 5 },
        }), (data) => `${data.edges.length} 条训练交互 · ${data.embedding_dim} 维初始嵌入`)
      } catch (cause) {
        if (!signal.aborted) explainError.value = errorMessage(cause, '图与嵌入解释请求失败，请重新运行分析。')
      }
    } catch (cause) {
      if (!signal.aborted) error.value = cause instanceof RangeError ? cause.message : errorMessage(cause, '分析失败，请检查选中的用户和模型。')
    } finally {
      if (!signal.aborted) running.value = false
      activeRequest = undefined
    }
  }

  return { input, running, error, explainError, steps, result, explanation, analyze }
}
