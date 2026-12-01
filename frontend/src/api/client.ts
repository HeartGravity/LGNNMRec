type Query = Record<string, string | number | boolean | string[] | null | undefined>

interface Options {
  method?: 'GET' | 'POST' | 'PUT'
  params?: Query
  token?: string
  signal?: AbortSignal
  keepalive?: boolean
  body?: unknown
}

export class ApiError extends Error {
  constructor(public readonly status: number, message: string) {
    super(message)
    this.name = 'ApiError'
  }
}

const apiBase = (import.meta.env.VITE_API_BASE_URL || '/api/v1').replace(/\/$/, '')

export async function api<T>(path: string, options: Options = {}): Promise<T> {
  const query = new URLSearchParams()
  for (const [key, value] of Object.entries(options.params || {})) {
    if (Array.isArray(value)) value.forEach((item) => query.append(key, item))
    else if (value !== null && value !== undefined && value !== '') query.set(key, String(value))
  }
  const headers = new Headers({ Accept: 'application/json' })
  if (options.token) headers.set('Authorization', `Bearer ${options.token}`)
  if (options.body !== undefined) headers.set('Content-Type', 'application/json')

  const response = await fetch(apiBase + path + (query.size ? `?${query}` : ''), {
    method: options.method || 'GET',
    headers,
    signal: options.signal,
    keepalive: options.keepalive,
    body: options.body === undefined ? undefined : JSON.stringify(options.body),
  })
  if (!response.ok) {
    const payload = await response.json().catch(() => null)
    const detail = typeof payload?.detail === 'string' ? payload.detail : `HTTP ${response.status}`
    throw new ApiError(response.status, detail)
  }
  return (response.status === 204 ? undefined : await response.json()) as T
}

export function errorMessage(error: unknown, fallback = '暂时无法加载，请稍后重试。'): string {
  if (error instanceof ApiError) {
    if (error.status === 401) return '会话已失效，请重新登录。'
    if (error.status === 404) return '没有找到这项内容。'
    if (error.status === 422) return '请检查输入后重试。'
    if (error.status === 503) return '后端服务暂时不可用，请检查服务启动状态。'
  }
  if (error instanceof TypeError) return '无法连接后端，请检查 FastAPI 是否已启动。'
  return fallback
}

export type ApiOptions = Options
