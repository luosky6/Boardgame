/**
 * 计时显示与桌况交互的纯函数（不依赖平台，便于单元测试）。
 * 费用只由后端计算；这里只负责"已计时长"的显示（S4 spec §4.9）。
 */

import { SHANGHAI_OFFSET_MS, toShanghai } from '@boardgame/i18n'

/** 服务端时间 − 本机时间，用来校正手机时钟偏差 */
export function clockOffset(serverTime: string, localNow: number = Date.now()): number {
  return Date.parse(serverTime) - localNow
}

/** 已计时长，格式 "H:MM"；withSeconds 时为 "H:MM:SS" */
export function elapsed(startedAt: string, now: number, withSeconds = false): string {
  const total = Math.max(0, Math.floor((now - Date.parse(startedAt)) / 1000))
  const h = Math.floor(total / 3600)
  const m = Math.floor((total % 3600) / 60)
  const s = total % 60
  const mm = String(m).padStart(2, '0')
  return withSeconds ? `${h}:${mm}:${String(s).padStart(2, '0')}` : `${h}:${mm}`
}

/** 上海时间 "HH:MM" */
/** "MM-DD"（上海时间） */
export function dayText(iso: string): string {
  const d = toShanghai(Date.parse(iso))
  return `${String(d.getUTCMonth() + 1).padStart(2, '0')}-${String(d.getUTCDate()).padStart(2, '0')}`
}

export function clockText(iso: string): string {
  const d = toShanghai(Date.parse(iso))
  return `${String(d.getUTCHours()).padStart(2, '0')}:${String(d.getUTCMinutes()).padStart(2, '0')}`
}

/** 上海时间：当天只写 "HH:MM"，不是当天写 "MM-DD HH:MM" */
export function sinceText(at: number, now: number): string {
  const iso = new Date(at).toISOString()
  const sameDay = dayText(iso) === dayText(new Date(now).toISOString())
  return sameDay ? clockText(iso) : `${dayText(iso)} ${clockText(iso)}`
}

/**
 * 店员选的 "HH:MM"（上海时间）→ 不晚于 now 的最近一次该时刻（ISO）。
 * 例如现在 01:10，选 23:30 表示昨天 23:30。
 */
export function timeToIso(hhmm: string, now: number): string {
  const [h, m] = hhmm.split(':').map(Number)
  const local = new Date(now + SHANGHAI_OFFSET_MS)
  let t = Date.UTC(local.getUTCFullYear(), local.getUTCMonth(), local.getUTCDate(), h, m) - SHANGHAI_OFFSET_MS
  if (t > now) t -= 24 * 3600 * 1000
  return new Date(t).toISOString()
}

/**
 * 玩家标记的颜色深浅：开始得越早越深。按本桌最早到最晚线性映射到 0~3 四档。
 */
export function shadeLevels(startedAts: string[]): number[] {
  const ts = startedAts.map((s) => Date.parse(s))
  const min = Math.min(...ts)
  const max = Math.max(...ts)
  if (!ts.length || max === min) return ts.map(() => 3)
  return ts.map((t) => 3 - Math.round(((t - min) / (max - min)) * 3))
}

export interface Rect {
  id: string
  left: number
  top: number
  width: number
  height: number
}

/** 拖动松手时命中的桌卡（坐标都是页面坐标）；没命中返回 undefined */
export function hitTest(rects: Rect[], x: number, y: number): string | undefined {
  return rects.find((r) => x >= r.left && x <= r.left + r.width && y >= r.top && y <= r.top + r.height)?.id
}

/** "新"标记：本机记下的已看过的 "玩家ID:是否绑定"；不在集合里的就是新的 */
export function seatMark(id: string, bound: boolean): string {
  return `${id}:${bound ? 1 : 0}`
}

/** 从绑定变为未绑定是解绑，不能当成登记了新访客。 */
export function freshSeat(id: string, bound: boolean, seen: string[]): boolean {
  return !seen.includes(seatMark(id, true)) && (bound || !seen.includes(seatMark(id, false)))
}

/** 支付过期后多等一会儿：后端每分钟关闭一次过期支付，留出查单时间 */
const PAY_GRACE_MS = 90_000
/** 还没拿到过支付信息（一直请求失败）时，最多试这么久 */
const PAY_UNKNOWN_MS = 6 * 60_000

/** C-08 是否继续轮询（S28d）：到这笔支付的过期时间 + 90 秒为止；now 已用服务端时间校正 */
export function keepPolling(expiresAt: string | null | undefined, startedAt: number, now: number): boolean {
  return now < (expiresAt ? Date.parse(expiresAt) + PAY_GRACE_MS : startedAt + PAY_UNKNOWN_MS)
}
