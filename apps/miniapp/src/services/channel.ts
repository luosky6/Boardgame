import { storage, track } from '@/adapters'
import { call } from './api'
import { DEFAULT_KEEP_DAYS, isFresh, normalizeKeepDays } from './channelRule'

/**
 * 获客渠道（DAT-03，S13a spec §4.3）：入口带 ch=<渠道编号> 时记在本地若干天（天数来自后端 dat/public-settings，读不到用 7，S23），
 * 登录建账户时一起交给后端；后端只对新账户记来源。编号格式不对的直接忽略。
 */
const KEY = 'acq.channel'
let keepDays = DEFAULT_KEEP_DAYS
const CODE = /^[a-z0-9][a-z0-9-]{1,31}$/

interface Stored {
  code: string
  at: number
}

/** 小程序启动时读一次（免登录接口）；读不到就沿用默认 7 天 */
export async function loadKeepDays(): Promise<void> {
  try {
    const r = await call<{ channel_keep_days: number }>('/api/v1/dat/public-settings', { quiet401: true })
    keepDays = normalizeKeepDays(r.channel_keep_days)
  } catch {
    keepDays = DEFAULT_KEEP_DAYS
  }
}

export function rememberChannel(raw: string | undefined): void {
  const code = (raw ?? '').trim().toLowerCase()
  if (!CODE.test(code)) return
  storage.set<Stored>(KEY, { code, at: Date.now() })
  track.track('channel_open', { channel: code }, { page_id: 'ENTRY', entry: 'share' })
}

export function currentChannel(): string | undefined {
  const s = storage.get<Stored>(KEY)
  if (!s || typeof s.code !== 'string') return undefined
  return isFresh(s.at, Date.now(), keepDays) ? s.code : undefined
}

/**
 * 邀请人（S18，MBR-11）：入口带 ref=<邀请人用户编号> 时记在本地若干天（天数来自后端 dat/public-settings，读不到用 7，S23），登录建账户时交给后端；
 * 后端只对新账户记邀请人，邀请自己无效。编号格式不对的直接忽略。
 */
const REF_KEY = 'acq.ref'
const REF = /^U\d{6,10}$/

export function rememberReferrer(raw: string | undefined): void {
  const code = (raw ?? '').trim().toUpperCase()
  if (!REF.test(code)) return
  storage.set<Stored>(REF_KEY, { code, at: Date.now() })
}

export function currentReferrer(): string | undefined {
  const s = storage.get<Stored>(REF_KEY)
  if (!s || typeof s.code !== 'string') return undefined
  return isFresh(s.at, Date.now(), keepDays) ? s.code : undefined
}
