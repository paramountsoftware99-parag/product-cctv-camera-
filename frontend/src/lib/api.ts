// Thin API client. Auth uses an httpOnly cookie set by the server (no tokens in browser storage).
export class ApiError extends Error {
  status: number
  constructor(status: number, message: string) { super(message); this.status = status }
}

const BASE = '/api/v1'
let onUnauthorized: (() => void) | null = null
export const setUnauthorizedHandler = (fn: () => void) => { onUnauthorized = fn }

function msg(detail: unknown): string {
  if (typeof detail === 'string') return detail
  if (Array.isArray(detail)) return detail.map((d: any) => `${(d.loc || []).slice(1).join('.')}: ${d.msg}`).join('; ')
  return 'Request failed'
}

export async function request<T = any>(method: string, path: string, body?: unknown, opts: { raw?: boolean; params?: Record<string, any> } = {}): Promise<T> {
  let url = BASE + path
  if (opts.params) {
    const q = new URLSearchParams()
    Object.entries(opts.params).forEach(([k, v]) => { if (v !== undefined && v !== null && v !== '') q.set(k, String(v)) })
    const s = q.toString(); if (s) url += (url.includes('?') ? '&' : '?') + s
  }
  const init: RequestInit = { method, credentials: 'include', headers: {} }
  if (body instanceof FormData) init.body = body
  else if (body !== undefined) { init.body = JSON.stringify(body); (init.headers as any)['Content-Type'] = 'application/json' }
  let res: Response
  try { res = await fetch(url, init) } catch { throw new ApiError(0, 'Cannot reach the server. Check your connection.') }
  if (res.status === 401 && !path.startsWith('/auth/login')) { onUnauthorized?.() }
  if (!res.ok) {
    let detail: unknown = res.statusText
    try { detail = (await res.json()).detail } catch { /* not json */ }
    throw new ApiError(res.status, msg(detail))
  }
  if (opts.raw) return res as unknown as T
  const ct = res.headers.get('content-type') || ''
  return (ct.includes('application/json') ? res.json() : res.text()) as Promise<T>
}

export const api = {
  get: <T = any>(p: string, params?: Record<string, any>) => request<T>('GET', p, undefined, { params }),
  post: <T = any>(p: string, body?: unknown, params?: Record<string, any>) => request<T>('POST', p, body, { params }),
  put: <T = any>(p: string, body?: unknown) => request<T>('PUT', p, body),
  del: <T = any>(p: string, params?: Record<string, any>) => request<T>('DELETE', p, undefined, { params }),
}

export async function download(path: string, params: Record<string, any>, fallbackName: string) {
  const res = await request<Response>('GET', path, undefined, { raw: true, params })
  const blob = await res.blob()
  const cd = res.headers.get('content-disposition') || ''
  const name = /filename="([^"]+)"/.exec(cd)?.[1] || fallbackName
  const a = document.createElement('a'); a.href = URL.createObjectURL(blob); a.download = name; a.click()
  setTimeout(() => URL.revokeObjectURL(a.href), 2000)
}

export const fmtDate = (s?: string | null) => s ? new Date(s).toLocaleString() : '—'
export const fmtNum = (n?: number | null, d = 0) => n === null || n === undefined ? '—' : Number(n).toLocaleString(undefined, { maximumFractionDigits: d || 3 })
