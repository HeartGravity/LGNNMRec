import { onBeforeUnmount, onMounted, ref, watch } from 'vue'
import { api } from '../api/client'
import { accountContext, session, sessionApi } from '../api/session'

interface Visit {
  movieId: number
  token: string
  startedAt: number | null
  elapsedMs: number
  lastSent: number
  viewId?: number
}

export const viewRevision = ref(0)

export function useMovieVisit(visibleMovieId: () => number | null) {
  const error = ref(false)
  let visit: Visit | null = null
  let timer: number | undefined
  const foreground = () => document.visibilityState === 'visible'

  function pause(record: Visit) {
    if (record.startedAt === null) return
    record.elapsedMs += performance.now() - record.startedAt
    record.startedAt = null
  }

  function flush(record: Visit, keepalive = false) {
    const elapsed = record.elapsedMs + (record.startedAt === null ? 0 : performance.now() - record.startedAt)
    const seconds = Math.floor(elapsed / 1000)
    if (!record.viewId || seconds <= record.lastSent) return
    const previous = record.lastSent
    record.lastSent = seconds
    void api<void>(`/movies/${record.movieId}/views/${record.viewId}`, {
      method: 'PUT', token: record.token, keepalive, body: { dwell_seconds: seconds },
    }).then(() => {
      if (session.token === record.token) viewRevision.value++
    }, () => {
      if (record.lastSent === seconds) record.lastSent = previous
    })
  }

  function finish() {
    if (!visit) return
    const record = visit
    visit = null
    pause(record)
    flush(record, true)
  }

  async function start() {
    const movieId = visibleMovieId()
    if (!movieId || !accountContext.value || visit) return
    const record: Visit = {
      movieId, token: session.token, startedAt: foreground() ? performance.now() : null,
      elapsedMs: 0, lastSent: 0,
    }
    visit = record
    error.value = false
    try {
      const result = await sessionApi<{ view_id: number }>(`/movies/${movieId}/views`, {
        method: 'POST', body: { persona_app_user_id: session.me?.persona?.app_user_id ?? null },
      })
      record.viewId = result.view_id
      if (session.token === record.token) viewRevision.value++
      if (visit !== record || !foreground()) flush(record, true)
    } catch {
      if (visit === record) {
        visit = null
        error.value = true
      }
    }
  }

  function handleVisibility() {
    if (!visit) return
    if (foreground()) visit.startedAt ??= performance.now()
    else {
      pause(visit)
      flush(visit, true)
    }
  }

  function onPageHide() {
    if (visit) {
      pause(visit)
      flush(visit, true)
    }
  }

  watch([visibleMovieId, accountContext], () => {
    finish()
    error.value = false
    void start()
  }, { immediate: true })

  onMounted(() => {
    document.addEventListener('visibilitychange', handleVisibility)
    window.addEventListener('pagehide', onPageHide)
    window.addEventListener('pageshow', handleVisibility)
    timer = window.setInterval(() => { if (visit) flush(visit) }, 15000)
  })
  onBeforeUnmount(() => {
    document.removeEventListener('visibilitychange', handleVisibility)
    window.removeEventListener('pagehide', onPageHide)
    window.removeEventListener('pageshow', handleVisibility)
    window.clearInterval(timer)
    finish()
  })

  return { error, retry: start }
}
