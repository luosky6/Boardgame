/**
 * 预约的日期时间换算（纯函数，test/reserve-time.test.mjs）。门店在上海时区；后端存 UTC。
 */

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
  if (minutes < 60) return `${minutes} 分钟`
  return `${Number((minutes / 60).toFixed(1))} 小时`
}
