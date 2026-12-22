/**
 * 设置的版本（S28e §3）：读取时后端在 X-Config-Base 里给出版本，保存同一个接口时原样带回；
 * 期间被别人改过，后端拒绝保存（PLT_CONFIG_CHANGED），不会覆盖别人的改动。
 */
export const CONFIG_BASE = 'X-Config-Base'

export function createConfigBase() {
  const seen = new Map<string, string>()
  const path = (url: string) => new URL(url).pathname
  return {
    onRequest(request: Request) {
      const base = seen.get(path(request.url))
      // 工作台的改设置卡片自己带空值：它在确认时已经核对过，不用页面上读到的版本
      if (request.method === 'PUT' && base && !request.headers.has(CONFIG_BASE)) request.headers.set(CONFIG_BASE, base)
    },
    onResponse(request: Request, response: Response) {
      const base = response.headers.get(CONFIG_BASE)
      if (response.ok && base && (request.method === 'GET' || request.method === 'PUT')) seen.set(path(request.url), base)
    }
  }
}
