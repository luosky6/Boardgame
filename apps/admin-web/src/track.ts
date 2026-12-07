import { uuid4 } from '@boardgame/api-client'
import { api } from './api'

/**
 * 后台埋点（DAT-02）：只记页面浏览（page_id = 菜单编号 M-xx）。攒 10 秒或 20 条发一次，失败的留到下次；
 * 服务端按事件 id 去重。不记任何个人资料。
 */
const CLIENT_KEY = 'track.client'
const queue: Record<string, unknown>[] = []
let timer: ReturnType<typeof setTimeout> | undefined

function clientId(): string {
  let id = localStorage.getItem(CLIENT_KEY)
  if (!id) {
    id = uuid4()
    localStorage.setItem(CLIENT_KEY, id)
  }
  return id
}

async function flush() {
  timer = undefined
  const batch = queue.splice(0, 50)
  if (!batch.length) return
  const { response } = await api.POST('/api/v1/dat/track', { body: { events: batch } }).catch(() => ({ response: undefined }))
  if (!response || response.status >= 500) queue.unshift(...batch)
  if (queue.length && !timer) timer = setTimeout(flush, 10_000)
}

export function trackPage(pageId: string) {
  queue.push({
    id: uuid4(),
    event_name: 'page_view',
    occurred_at: new Date().toISOString(),
    client_id: clientId(),
    app: 'admin-web',
    page_id: pageId,
    entry: 'direct',
    props: {}
  })
  if (queue.length >= 20) void flush()
  else if (!timer) timer = setTimeout(flush, 10_000)
}
