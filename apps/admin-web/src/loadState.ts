/** 一次读取现在是什么情况（S47）。0 和“没读出来”必须分得开，所以界面上不能只看有没有数据。 */
export type LoadState = 'loading' | 'ok' | 'stale' | 'denied' | 'failed'

interface Query {
  data: unknown
  error: unknown
}

const statusOf = (e: unknown) => (e as { status?: number } | null | undefined)?.status

export function loadState(q: Query): LoadState {
  if (statusOf(q.error) === 403) return 'denied'
  if (q.data !== undefined) return q.error ? 'stale' : 'ok'
  return q.error ? 'failed' : 'loading'
}

/** 要提醒用户的读取失败：没有权限、不存在、登录过期不算 */
export const isLoadFailure = (e: unknown): boolean => !!e && ![401, 403, 404].includes(statusOf(e) ?? 0)

/** 几部分相加：有一部分不知道，合计就不知道；没有权限的不计入，全都没有权限时没有合计 */
export function sumKnown(parts: { state: LoadState; n: number }[]): number | undefined {
  const mine = parts.filter((p) => p.state !== 'denied')
  if (!mine.length || mine.some((p) => p.state === 'loading' || p.state === 'failed')) return undefined
  return mine.reduce((a, p) => a + p.n, 0)
}
