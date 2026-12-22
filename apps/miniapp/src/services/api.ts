import { t, translateError } from '@boardgame/i18n'
import { nav, request, storage } from '@/adapters'
import { ROUTES } from '@/routes'
import { detailedErrorText } from './reasons'

/**
 * 小程序访问后端的唯一入口：自动带令牌；写操作自动带幂等键；统一错误格式（api-conventions.md）。
 * 401 表示会话失效：清掉本地令牌并回到登录页。
 */
export const TOKEN_KEY = 'session.token'

export interface ApiErrorBody {
  code: string
  message: string
  details?: Record<string, unknown>
}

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

type Method = 'GET' | 'POST' | 'PUT' | 'PATCH' | 'DELETE'

export interface CallOptions {
  method?: Method
  body?: unknown
  /** 签发令牌的接口不走幂等记录（api-conventions.md），传 false 不带幂等键 */
  idempotent?: boolean
  /** 401 时不跳登录页（登录页自己调用时用） */
  quiet401?: boolean
  /** 不需要登录的接口：本机令牌失效时清掉令牌，按没登录再取一次，不跳登录页 */
  public?: boolean
  /** 毫秒；不填用平台默认值（60 秒） */
  timeout?: number
  /** 指定幂等键（S27b：门店助手卡片用卡片编号，重复确认只执行一次）；不填自动生成 */
  idempotencyKey?: string
  /** 请求编号（S27b：`agtcard-<卡片编号>`，原接口写审计时记下） */
  requestId?: string
}

export function newIdempotencyKey(): string {
  const rand = () => Math.random().toString(16).slice(2, 10)
  return `${Date.now().toString(16)}-${rand()}-${rand()}`
}

export async function call<T>(path: string, opts: CallOptions = {}): Promise<T> {
  const method = opts.method ?? 'GET'
  const header: Record<string, string> = { 'Content-Type': 'application/json' }
  const token = storage.get<string>(TOKEN_KEY)
  if (token) header.Authorization = `Bearer ${token}`
  if (method !== 'GET' && opts.idempotent !== false) header['Idempotency-Key'] = opts.idempotencyKey ?? newIdempotencyKey()
  if (opts.requestId) header['X-Request-ID'] = opts.requestId

  let res
  try {
    res = await request<T | ApiErrorBody>(path, { method, data: opts.body, header, timeout: opts.timeout })
  } catch {
    throw new ApiError(0, 'NETWORK', t('网络不可用，请稍后重试'))
  }
  if (res.status >= 200 && res.status < 300) return res.data as T

  const body = (res.data ?? {}) as Partial<ApiErrorBody>
  const err = new ApiError(res.status, body.code ?? `HTTP_${res.status}`, body.message ?? t('请求失败（{{status}}）', { status: res.status }), body.details ?? {})
  if (res.status === 401 && opts.public) {
    if (!token) throw err
    storage.set(TOKEN_KEY, '')
    return call<T>(path, opts)
  }
  if (res.status === 401 && !opts.quiet401) {
    storage.set(TOKEN_KEY, '')
    nav.reLaunch(ROUTES.customer.C15Login)
  }
  throw err
}

/** 页面里展示错误用：中文显示后端原文，英文 / 日文按错误码翻译，没有译文显示原文（S22 spec §1） */
export const errorText = (e: unknown) =>
  e instanceof ApiError ? (detailedErrorText(e.code, e.details) ?? translateError(e.code, e.message, undefined, e.details)) : t('操作失败，请重试')
