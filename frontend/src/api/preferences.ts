import { ref } from 'vue'
import { accountContext, sessionApi } from './session'
import type { Preference, PreferenceDetail, PreferenceInput } from './types'

export const preferenceRevision = ref(0)
const pending = new Map<string, Promise<PreferenceDetail>>()

export function readPreference(movieId: number, signal?: AbortSignal) {
  return sessionApi<PreferenceDetail>(`/me/movies/${movieId}/preference`, { signal })
}

export function preferenceInput(value: Preference): PreferenceInput {
  return {
    rating: value.rating, is_favorite: value.is_favorite, is_disliked: value.is_disliked,
    watched: Boolean(value.watched_at), is_hidden: value.is_hidden,
  }
}

export function changePreference(movieId: number, edit: (value: PreferenceInput) => Partial<PreferenceInput>) {
  const context = accountContext.value
  const key = `${context}:${movieId}`
  const path = `/me/movies/${movieId}/preference`

  function requireSameContext() {
    if (!context || context !== accountContext.value) throw new Error('Viewing identity changed')
  }

  async function save(): Promise<PreferenceDetail> {
    requireSameContext()
    const current = await readPreference(movieId)
    requireSameContext()
    const input = preferenceInput(current)
    const result = await sessionApi<Preference>(path, { method: 'PUT', body: { ...input, ...edit(input) } })
    if (context === accountContext.value) preferenceRevision.value++
    return { ...result, baseline_rating: current.baseline_rating }
  }

  const request = Promise.resolve(pending.get(key)).catch(() => undefined).then(save)
  pending.set(key, request)
  const clean = () => { if (pending.get(key) === request) pending.delete(key) }
  void request.then(clean, clean)
  return request
}
