import { onBeforeUnmount, reactive, ref, shallowRef } from 'vue'
import { api, errorMessage } from '../api/client'
import type { Comparison, Cutoff, DatasetHistory, Split } from './types'

type PhaseState = 'pending' | 'running' | 'complete' | 'error'
const newPhases = () => ['用户与训练历史', '模型准备与排名'].map(title => ({
  title, state: 'pending' as PhaseState, detail: '', elapsed: null as number | null,
}))

export function useInference() {
  const input = reactive({
    userField: 'user_idx' as 'user_id' | 'user_idx',
    userNumber: 0 as number | '',
    modelKey: '',
    comparisonKeys: [] as string[],
    split: 'valid' as Split,
    topK: 20 as Cutoff,
  })
  const running = ref(false)
  const error = ref('')
  const steps = ref(newPhases())
  const result = shallowRef<Comparison | null>(null)
  let active: AbortController | undefined
  onBeforeUnmount(() => active?.abort())

  async function analyze() {
    if (running.value) return
    error.value = ''
    const { userNumber, userField, modelKey, comparisonKeys, split, topK } = input
    if (typeof userNumber !== 'number' || !Number.isInteger(userNumber)
      || userNumber < (userField === 'user_idx' ? 0 : 1) || userNumber > 2_147_483_647) {
      error.value = userField === 'user_idx' ? '请输入从 0 开始的整数模型索引。' : '请输入大于 0 的整数用户 ID。'
      return
    }
    if (!modelKey) {
      error.value = '请选择一个在线模型。'
      return
    }

    const user = { [userField]: userNumber }
    const keys = [...new Set([modelKey, ...comparisonKeys])]
    const controller = new AbortController()
    const { signal } = controller
    active = controller
    steps.value = newPhases()
    result.value = null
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
      await stage(0, async () => {
        const history = await api<DatasetHistory>('/dataset/users/ratings', {
          signal, params: { ...user, split: 'train', page_size: 1 },
        })
        if (history.user_idx === null) throw new RangeError('该用户没有模型索引，请选择已映射的 MovieLens 用户。')
        return history
      }, history => `模型索引 ${history.user_idx} · 过滤 ${history.total} 部训练电影`)
      result.value = await stage(1, () => api<Comparison>('/evaluation/compare', {
        signal, params: { ...user, model_key: keys, split, top_k: topK },
      }), data => `${data.models.length} 个模型 · Top-${topK} · ${data.data_split.source_file} 命中标注`)
    } catch (cause) {
      if (!signal.aborted) error.value = cause instanceof RangeError ? cause.message : errorMessage(cause, '分析失败，请检查选中的用户和模型。')
    } finally {
      if (!signal.aborted) running.value = false
      active = undefined
    }
  }

  return { input, running, error, steps, result, analyze }
}
