/**
 * 计时显示与桌况交互的纯函数（不依赖平台，便于单元测试）。
 * 费用只由后端计算；这里只负责"已计时长"的显示（S4 spec §4.9）。
 */

const SHANGHAI_OFFSET_MS = 8 * 3600 * 1000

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
  const d = new Date(Date.parse(iso) + SHANGHAI_OFFSET_MS)
  return `${String(d.getUTCMonth() + 1).padStart(2, '0')}-${String(d.getUTCDate()).padStart(2, '0')}`
}

export function clockText(iso: string): string {
  const d = new Date(Date.parse(iso) + SHANGHAI_OFFSET_MS)
  return `${String(d.getUTCHours()).padStart(2, '0')}:${String(d.getUTCMinutes()).padStart(2, '0')}`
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
