/**
 * 预约的日期时间换算（纯函数，test/reserve-time.test.mjs）。门店在上海时区；后端存 UTC。
 */

import type { components } from '@boardgame/api-client'
import { fmtWeekday, SHANGHAI_OFFSET_MS, t, toShanghai } from '@boardgame/i18n'

const DAY_MS = 24 * 3600 * 1000

const pad = (n: number) => String(n).padStart(2, '0')
const formatMinute = (minute: number) => `${pad(Math.floor(minute / 60))}:${pad(minute % 60)}`

/** 上海日期 "YYYY-MM-DD"；days 为相对 now 的天数 */
export function dayOf(now: number, days = 0): string {
  const d = toShanghai(now + days * DAY_MS)
  return `${d.getUTCFullYear()}-${pad(d.getUTCMonth() + 1)}-${pad(d.getUTCDate())}`
}

/** 上海 "YYYY-MM-DD" + "HH:MM" → ISO（UTC） */
export function localToIso(day: string, hhmm: string): string {
  const [y, mo, d] = day.split('-').map(Number)
  const [h, m] = hhmm.split(':').map(Number)
  return new Date(Date.UTC(y, mo - 1, d, h, m) - SHANGHAI_OFFSET_MS).toISOString()
}

/** ISO → 上海 { day: "YYYY-MM-DD", time: "HH:MM" } */
export function isoToLocal(iso: string): { day: string; time: string } {
  const d = toShanghai(Date.parse(iso))
  return {
    day: `${d.getUTCFullYear()}-${pad(d.getUTCMonth() + 1)}-${pad(d.getUTCDate())}`,
    time: `${pad(d.getUTCHours())}:${pad(d.getUTCMinutes())}`
  }
}

/** "12-05 19:00~22:00"（跨午夜时结束时间照常显示） */
export function slotText(startIso: string, endIso: string): string {
  const s = isoToLocal(startIso)
  const e = isoToLocal(endIso)
  return `${s.day.slice(5)} ${s.time}~${e.time}`
}

/** 时长 "3 小时" / "1.5 小时" / "45 分钟" */
export function minutesText(minutes: number): string {
  if (minutes < 60) return t('{{count}} 分钟', { count: minutes })
  return t('{{count}} 小时', { count: Number((minutes / 60).toFixed(1)) })
}

/** 日期条上的一格："今天 / 明天 / 周三" + "12/09"（S14c） */
export function dayChip(day: string, index: number): { top: string; bottom: string } {
  const w = new Date(`${day}T00:00:00Z`).getUTCDay()
  return { top: index === 0 ? t('今天') : index === 1 ? t('明天') : fmtWeekday(w), bottom: day.slice(5).replace('-', '/') }
}

/** 开始时间的可选时段（每 30 分钟一格，from~to 含两端）；今天已过去的时段标记 past（S14c） */
export function slotsOf(day: string, now: number, from = '10:00', to = '23:30'): { time: string; past: boolean }[] {
  const [fh, fm] = from.split(':').map(Number)
  const [th, tm] = to.split(':').map(Number)
  const out: { time: string; past: boolean }[] = []
  for (let m = fh * 60 + fm; m <= th * 60 + tm; m += 30) {
    const time = formatMinute(m)
    out.push({ time, past: Date.parse(localToIso(day, time)) <= now })
  }
  return out
}

type StoreHours = Pick<components['schemas']['StoreOut'], 'business_day_cutoff' | 'business_hours'>
type StartRange = { start: string; end: string }
const weekdays = ['sun', 'mon', 'tue', 'wed', 'thu', 'fri', 'sat'] as const

function clockMinutes(time: string): number {
  const [h, m, s = 0] = time.split(':').map(Number)
  return h * 60 + m + s / 60
}

/** 上海自然日内可预约的开始时间（含两端）。按 S7a _check_time，先按切日划分，再核对整段营业时间。 */
export function reservationRanges(store: StoreHours, day: string, minutes: number, now: number, maxDays: number): StartRange[] {
  const midnight = Date.parse(localToIso(day, '00:00'))
  const weekday = toShanghai(midnight).getUTCDay()
  const cutoff = Math.ceil(clockMinutes(store.business_day_cutoff))
  const first = Math.floor((now - midnight) / 60000) + 1
  const last = Math.floor((now + maxDays * DAY_MS - midnight) / 60000)
  const ranges: StartRange[] = []
  // 切日前用上一营业日的开关门时间，切日后用当天的。结束可以越过切日，但不能晚于打烊。
  for (const offset of [-1, 0]) {
    const hours = store.business_hours[weekdays[(weekday + offset + 7) % 7]]
    if (!hours) continue
    const open = clockMinutes(hours.open)
    const close = clockMinutes(hours.close)
    const base = offset * 1440
    const start = Math.max(0, first, base + cutoff, base + Math.ceil(open))
    const end = Math.min(1439, last, base + 1440 + cutoff - 1, base + Math.floor(close) + (close <= open ? 1440 : 0) - minutes)
    if (start <= end) ranges.push({ start: formatMinute(start), end: formatMinute(end) })
  }
  return ranges
}

export function canStart(ranges: StartRange[], time: string): boolean {
  return /^([01]\d|2[0-3]):[0-5]\d$/.test(time) && ranges.some((r) => r.start <= time && time <= r.end)
}

/** 快捷格按整点和半点排列。最后只剩几分钟可选时，保留一个入口。 */
export function reservationSlots(ranges: StartRange[]): string[] {
  return ranges.flatMap(({ start, end }) => {
    const slots: string[] = []
    const last = clockMinutes(end)
    for (let m = Math.ceil(clockMinutes(start) / 30) * 30; m <= last; m += 30) slots.push(formatMinute(m))
    return slots.length ? slots : [start]
  })
}
