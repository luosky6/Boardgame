import { t, translateError } from '@boardgame/i18n'
import { createApiClient, newIdempotencyKey, type components } from '@boardgame/api-client'
import { createConfigBase } from './config-base'

export type Schemas = components['schemas']

/**
 * 后台只通过生成的客户端访问后端（硬性规则 8）。同源，由 Nginx / Vite 代理到后端。
 * 令牌只放在本页 localStorage，会话 12 小时；401 时清掉令牌并回到登录页。
 */
const TOKEN_KEY = 'admin.token'

export const getToken = () => localStorage.getItem(TOKEN_KEY)
export const setToken = (t: string | null) => (t ? localStorage.setItem(TOKEN_KEY, t) : localStorage.removeItem(TOKEN_KEY))

export const api = createApiClient({ baseUrl: window.location.origin, getToken })

const configBase = createConfigBase()

// 写操作自动带幂等键（api-conventions.md）；不需要的接口会忽略它
api.use({
  onRequest({ request }) {
    if (request.method !== 'GET' && !request.headers.has('Idempotency-Key')) {
      request.headers.set('Idempotency-Key', newIdempotencyKey())
    }
    configBase.onRequest(request)
    return request
  },
  onResponse({ request, response }) {
    configBase.onResponse(request, response)
    if (response.status === 401 && getToken() && !location.pathname.endsWith('/login')) {
      setToken(null)
      location.assign('/admin/login')
    }
    return response
  }
})

export class ApiError extends Error {
  constructor(
    readonly status: number,
    readonly code: string,
    message: string,
    readonly details: Record<string, unknown> = {}
  ) {
    super(message)
  }
}

/** openapi-fetch 的结果 → 数据或抛出 ApiError（统一错误格式 {code, message, details}） */
export async function unwrap<T>(p: Promise<{ data?: T; error?: unknown; response: Response }>): Promise<T> {
  const { data, error, response } = await p
  if (error !== undefined || !response.ok) {
    const e = (error ?? {}) as { code?: string; message?: string; details?: Record<string, unknown>; detail?: unknown }
    const msg = e.message ?? (e.detail ? t('输入不合法，请检查后重试') : t('请求失败（{{status}}）', { status: response.status }))
    throw new ApiError(response.status, e.code ?? `HTTP_${response.status}`, msg, e.details ?? {})
  }
  return data as T
}

/** 页面里展示错误：中文显示后端原文，英文 / 日文按错误码翻译，没有译文显示原文（S22 spec §1） */
/** 数值超出允许范围（422）时后端给出界限，提示里写明，不用猜是哪里不对 */
function rangeText(e: ApiError): string | undefined {
  if (e.code !== 'CORE_VALIDATION_FAILED' || !Array.isArray(e.details.errors)) return undefined
  const ctx = (e.details.errors[0] as { ctx?: { ge?: number; le?: number } } | undefined)?.ctx
  if (typeof ctx?.ge === 'number') return t('超出允许范围：不能小于 {{n}}', { n: ctx.ge })
  if (typeof ctx?.le === 'number') return t('超出允许范围：不能大于 {{n}}', { n: ctx.le })
}

export const errorText = (e: unknown) =>
  e instanceof ApiError ? (rangeText(e) ?? translateError(e.code, e.message, undefined, e.details)) : e instanceof Error ? translateError(undefined, e.message) : t('操作失败')
