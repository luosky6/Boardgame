import { formatFen } from '@boardgame/i18n'

/** 金额换算：后端一律整数分，后台只在显示和输入时换算（按字符串拆分，不用浮点乘法）。 */
export function fenToYuan(fen: number): string {
  const sign = fen < 0 ? '-' : ''
  const abs = Math.abs(Math.trunc(fen))
  return `${sign}${Math.floor(abs / 100)}.${String(abs % 100).padStart(2, '0')}`
}

/** 分 → "¥12.50"（英文 / 日文 "CN¥12.50"，S22 spec §3）；空值 "—" */
export const yuan = (fen: number | null | undefined) => (fen === null || fen === undefined ? '—' : formatFen(fen))

/** 元 → 分；只接受非负、最多两位小数，不合法返回 null */
export function yuanToFen(text: string): number | null {
  const m = /^(\d{1,8})(?:\.(\d{0,2}))?$/.exec(text.trim())
  if (!m) return null
  return Number(m[1]) * 100 + Number((m[2] ?? '').padEnd(2, '0'))
}
