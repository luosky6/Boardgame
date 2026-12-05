import type { NotifyAdapter } from './index'

export const mockNotify: NotifyAdapter = {
  async requestSubscribe(templateIds) {
    console.info('[mock notify] 已授权', templateIds)
    return Object.fromEntries(templateIds.map((id) => [id, 'accept' as const]))
  }
}
