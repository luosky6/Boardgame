import { formatFen } from '@boardgame/i18n'

/**
 * 金额换算（纯函数，test/money.test.mjs）。后端一律整数分；前端只在显示和输入时换算，不做任何计费。
 */

/** 分 → "12.50"（负数带负号） */
export function fenToYuan(fen: number): string {
  const sign = fen < 0 ? '-' : ''
  const abs = Math.abs(Math.trunc(fen))
  return `${sign}${Math.floor(abs / 100)}.${String(abs % 100).padStart(2, '0')}`
}

/** "¥12.50"；负数 "-¥12.50"（英文 / 日文 "CN¥12.50"，S22 spec §3） */
export const yuan = (fen: number) => formatFen(fen)

/** 输入的元 → 分：只接受非负、最多两位小数；不合法返回 null。按字符串拆分，避免浮点误差。 */
export function yuanToFen(text: string): number | null {
  const m = /^(\d{1,8})(?:\.(\d{0,2}))?$/.exec(text.trim())
  if (!m) return null
  return Number(m[1]) * 100 + Number((m[2] ?? '').padEnd(2, '0'))
}

/** 报价剩余时间 "m:ss"；已过期返回 null */
export function remainText(expiresAt: string | null | undefined, now: number): string | null {
  if (!expiresAt) return null
  const ms = Date.parse(expiresAt) - now
  if (ms <= 0) return null
  const s = Math.floor(ms / 1000)
  return `${Math.floor(s / 60)}:${String(s % 60).padStart(2, '0')}`
}
