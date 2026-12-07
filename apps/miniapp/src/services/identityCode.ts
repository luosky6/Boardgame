/**
 * 会员码（代码里叫身份码，IAM-05）的出示逻辑，纯函数，便于测试（S14a）。
 * 码 60 秒有效，打开期间每 50 秒换一次；关闭即停止。
 */
export const CODE_REFRESH_MS = 50_000

/** 点底部导航"会员码"：没登录先去登录页，登录了直接弹层 */
export function codeTabAction(loggedIn: boolean): 'login' | 'sheet' {
  return loggedIn ? 'sheet' : 'login'
}

interface Clock {
  setInterval: (fn: () => void, ms: number) => unknown
  clearInterval: (id: unknown) => void
}

/** 立刻取一次码，之后按周期刷新；返回停止函数（关闭弹层时调用，之后不再请求） */
export function startCodeRefresh(fetchCode: () => void, clock: Clock = globalThis as unknown as Clock, ms = CODE_REFRESH_MS): () => void {
  let stopped = false
  const tick = () => {
    if (!stopped) fetchCode()
  }
  tick()
  const id = clock.setInterval(tick, ms)
  return () => {
    stopped = true
    clock.clearInterval(id)
  }
}

/** 离过期还有几秒（不小于 0），用于"N 秒后自动刷新" */
export function secondsLeft(expiresAt: string, now: number = Date.now()): number {
  return Math.max(0, Math.ceil((Date.parse(expiresAt) - now) / 1000))
}
