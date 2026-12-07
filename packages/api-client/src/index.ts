/**
 * 后端 API 客户端。类型全部来自 ./schema.d.ts（由 `make api` 从 OpenAPI 生成，禁止手改）。
 * 三端只通过这里访问后端。
 */
import createClient, { type Middleware } from 'openapi-fetch'
import type { paths, components } from './schema'

export type { paths, components }

/** 统一错误响应：{code, message, request_id, details} */
export interface ApiError {
  code: string
  message: string
  request_id: string | null
  details: Record<string, unknown>
}

export interface ClientOptions {
  baseUrl: string
  /** 平台相关的 fetch 实现（小程序端由适配层提供） */
  fetch?: typeof fetch
  getToken?: () => string | null | undefined
}

export function createApiClient(options: ClientOptions) {
  const client = createClient<paths>({ baseUrl: options.baseUrl, fetch: options.fetch })
  const auth: Middleware = {
    onRequest({ request }) {
      const token = options.getToken?.()
      if (token) request.headers.set('Authorization', `Bearer ${token}`)
      return request
    },
  }
  client.use(auth)
  return client
}

/**
 * 随机 UUID v4。crypto.randomUUID 只在安全上下文（HTTPS、localhost）里有，
 * 用 IP + HTTP 打开的验收环境没有它，退回 getRandomValues（不要求安全上下文）。
 */
export function uuid4(): string {
  const c = globalThis.crypto
  if (typeof c?.randomUUID === 'function') return c.randomUUID()
  const b = new Uint8Array(16)
  if (typeof c?.getRandomValues === 'function') c.getRandomValues(b)
  else for (let i = 0; i < 16; i++) b[i] = Math.floor(Math.random() * 256)
  b[6] = (b[6] & 0x0f) | 0x40
  b[8] = (b[8] & 0x3f) | 0x80
  const h = Array.from(b, (x) => x.toString(16).padStart(2, '0')).join('')
  return `${h.slice(0, 8)}-${h.slice(8, 12)}-${h.slice(12, 16)}-${h.slice(16, 20)}-${h.slice(20)}`
}

/** 写接口使用的幂等键 */
export function newIdempotencyKey(): string {
  return uuid4()
}
