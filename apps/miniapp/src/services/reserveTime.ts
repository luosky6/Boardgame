/**
 * 预约的日期时间换算（纯函数，test/reserve-time.test.mjs）。门店在上海时区；后端存 UTC。
 */

import { fmtWeekday, t } from '@boardgame/i18n'

const SHANGHAI_OFFSET_MS = 8 * 3600 * 1000
const DAY_MS = 24 * 3600 * 1000

const pad = (n: number) => String(n).padStart(2, '0')

/** 上海日期 "YYYY-MM-DD"；days 为相对 now 的天数 */
export function dayOf(now: number, days = 0): string {
  const d = new Date(now + SHANGHAI_OFFSET_MS + days * DAY_MS)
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
  const d = new Date(Date.parse(iso) + SHANGHAI_OFFSET_MS)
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
    const time = `${pad(Math.floor(m / 60))}:${pad(m % 60)}`
    out.push({ time, past: Date.parse(localToIso(day, time)) <= now })
  }
  return out
}
