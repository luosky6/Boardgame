import type { components } from '@boardgame/api-client'
import { auth, storage } from '@/adapters'
import { ApiError, call, TOKEN_KEY } from './api'
import { currentChannel, currentReferrer } from './channel'

export type LoginOut = components['schemas']['LoginOut']
export type SessionInfo = components['schemas']['SessionInfo']
export type MeOut = components['schemas']['MeOut']
export type StaffInfo = components['schemas']['StaffInfo']

/**
 * 登录会话。令牌存在本地；资料和员工身份每次进入关键页面时从 /auth/session 实时读取，
 * 不在本地长期缓存权限（权限以后端每次请求的校验为准）。
 */
let cached: SessionInfo | null = null

export const hasToken = () => !!storage.get<string>(TOKEN_KEY)

export async function login(): Promise<LoginOut> {
  const { code } = await auth.login()
  const out = await call<LoginOut>('/api/v1/iam/auth/wechat-login', {
    method: 'POST',
    body: { code, channel: currentChannel() ?? null, ref: currentReferrer() ?? null },
    idempotent: false,
    quiet401: true
  })
  storage.set(TOKEN_KEY, out.token)
  cached = { user: out.user, staff: out.staff ?? null }
  return out
}

export async function logout(): Promise<void> {
  try {
    await call('/api/v1/iam/auth/logout', { method: 'POST', idempotent: false, quiet401: true })
  } catch {
    // 会话已失效也照样清本地
  }
  storage.set(TOKEN_KEY, '')
  cached = null
}

/** 读取当前会话；未登录返回 null（不跳转） */
export async function loadSession(force = false): Promise<SessionInfo | null> {
  if (!hasToken()) return null
  if (cached && !force) return cached
  try {
    cached = await call<SessionInfo>('/api/v1/iam/auth/session', { quiet401: true })
    return cached
  } catch (e) {
    if (e instanceof ApiError && e.status === 401) {
      storage.set(TOKEN_KEY, '')
      cached = null
      return null
    }
    throw e
  }
}

export const setCachedUser = (user: MeOut) => {
  if (cached) cached = { ...cached, user }
}

/** 最近一次读到的用户；断网时会话读不出来，本机的待核对记录仍要按人找到（S52） */
export const cachedUserId = () => cached?.user.id

export const clearSessionCache = () => {
  cached = null
}

export const displayName = (u: { nickname?: string | null; code: string }) => u.nickname || u.code
