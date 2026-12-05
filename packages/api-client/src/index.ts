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

/** 写接口使用的幂等键 */
export function newIdempotencyKey(): string {
  return globalThis.crypto.randomUUID()
}
