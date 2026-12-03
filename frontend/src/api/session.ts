import { computed, reactive } from 'vue'
import { api, ApiError, type ApiOptions } from './client'
import type { Me, SessionResponse } from './types'

const key = 'lightgnn-session-v1'
const saved = readSavedSession()

export const session = reactive({
  token: saved?.token || '',
  expiresAt: saved?.expiresAt || '',
  me: null as Me | null,
  restoring: Boolean(saved),
})

export const accountContext = computed(() => session.me
  ? `${session.token}:${session.me.persona?.app_user_id ?? 'self'}`
  : '')

function readSavedSession(): { token: string; expiresAt: string } | null {
  try {
    const value = JSON.parse(sessionStorage.getItem(key) || 'null')
    if (typeof value?.token === 'string' && Date.parse(value.expiresAt) > Date.now()) return value
    sessionStorage.removeItem(key)
  } catch {
    return null
  }
  return null
}

function clearSession() {
  session.token = ''
  session.expiresAt = ''
  session.me = null
  sessionStorage.removeItem(key)
}

export function useSessionResponse(value: SessionResponse) {
  session.token = value.access_token
  session.expiresAt = value.expires_at
  session.me = { user: value.user, persona: value.persona }
  session.restoring = false
  sessionStorage.setItem(key, JSON.stringify({ token: session.token, expiresAt: session.expiresAt }))
}

export async function sessionApi<T>(path: string, options: ApiOptions = {}): Promise<T> {
  const token = session.token
  if (!token) throw new ApiError(401, 'No session')
  try {
    return await api<T>(path, { ...options, token })
  } catch (error) {
    if (error instanceof ApiError && error.status === 401 && token === session.token) clearSession()
    throw error
  }
}

export async function restoreSession() {
  const token = session.token
  if (!token) return
  try {
    const me = await sessionApi<Me>('/me')
    if (token === session.token) session.me = me
  } catch {
    if (token === session.token) session.me = null
  } finally {
    session.restoring = false
  }
}

export async function switchPersona(id: number | null) {
  const token = session.token
  const me = await sessionApi<Me>('/me/context', { method: 'PUT', body: { persona_app_user_id: id } })
  if (token === session.token) session.me = me
}

export async function enterAsGuest() {
  if (session.me?.user.account_type === 'guest') {
    if (session.me.persona) await switchPersona(null)
    return
  }
  const token = session.token
  const guest = await api<SessionResponse>('/auth/guest', { method: 'POST' })
  if (token === session.token) useSessionResponse(guest)
}

export async function enterPersona(id: number) {
  if (!session.me) await enterAsGuest()
  if (session.me?.persona?.app_user_id !== id) await switchPersona(id)
}

export async function saveOnboarding(genres: string[], favoriteMovieIds?: number[]) {
  const context = accountContext.value
  const me = await sessionApi<Me>('/me/onboarding', { method: 'PUT', body: { preferred_genres: genres, favorite_movie_ids: favoriteMovieIds } })
  if (context === accountContext.value) session.me = me
}

export async function signOut() {
  const token = session.token
  try {
    if (token) await sessionApi<void>('/auth/logout', { method: 'POST' })
  } catch (error) {
    if (!(error instanceof ApiError && error.status === 401)) throw error
  }
  if (token === session.token) clearSession()
}
