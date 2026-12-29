/** 日期范围上限的纯函数（S23，test/range-limit.test.mjs）：不碰接口，便于测试 */
const DAY_MS = 86_400_000

/** 区间包含首尾共几天（YYYY-MM-DD） */
export function spanDays(start: string, end: string): number {
  return Math.round((Date.parse(`${end}T00:00:00Z`) - Date.parse(`${start}T00:00:00Z`)) / DAY_MS) + 1
}

/** 按天平移（YYYY-MM-DD） */
export function shift(day: string, n: number): string {
  return new Date(Date.parse(`${day}T00:00:00Z`) + n * DAY_MS).toISOString().slice(0, 10)
}

/** 超过上限时把结束日期收回到「开始日 + 上限 − 1」；返回是否被收回 */
export function clampRange(range: [string, string], max: number | undefined): { range: [string, string]; clamped: boolean } {
  if (!max || spanDays(range[0], range[1]) <= max) return { range, clamped: false }
  const end = new Date(Date.parse(`${range[0]}T00:00:00Z`) + (max - 1) * DAY_MS).toISOString().slice(0, 10)
  return { range: [range[0], end], clamped: true }
}
