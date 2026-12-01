import { ref, shallowRef, watch } from 'vue'
import { errorMessage } from '../api/client'

export function useRequest<T>(key: () => unknown, load: (signal: AbortSignal) => Promise<T>, retainWithin?: () => unknown) {
  const data = shallowRef<T | null>(null)
  const loading = ref(true)
  const error = ref('')
  const revision = ref(0)
  let previousScope: unknown

  watch([key, revision], async (_, __, onCleanup) => {
    const controller = new AbortController()
    onCleanup(() => controller.abort())
    const scope = retainWithin?.()
    if (!retainWithin || scope !== previousScope) data.value = null
    previousScope = scope
    error.value = ''
    loading.value = true
    try {
      const result = await load(controller.signal)
      if (!controller.signal.aborted) data.value = result
    } catch (cause) {
      if (!controller.signal.aborted) error.value = errorMessage(cause)
    } finally {
      if (!controller.signal.aborted) loading.value = false
    }
  }, { immediate: true })

  return { data, loading, error, retry: () => { revision.value++ } }
}
