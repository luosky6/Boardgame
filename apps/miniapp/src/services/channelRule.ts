/**
 * 渠道码 / 邀请人在本机保留多久的纯函数（S23，dat.settings.channel_keep_days，test/channel-rule.test.mjs）。
 * 天数由小程序启动时读 dat/public-settings 得到；读不到用 7 天（规格 S23 §3 第 8 项）。
 */
export const DEFAULT_KEEP_DAYS = 7
const DAY_MS = 24 * 3600 * 1000

/** 保留天数的合法值：正整数，否则用默认 */
export function normalizeKeepDays(days: unknown): number {
  return typeof days === 'number' && Number.isInteger(days) && days > 0 ? days : DEFAULT_KEEP_DAYS
}

/** 记下的时间点 at 到 now 是否还在保留期内 */
export function isFresh(at: number, now: number, days: number): boolean {
  return now - at <= days * DAY_MS
}
