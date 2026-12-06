import { request, storage } from '../platform'
import type { TrackAdapter, TrackContext, TrackProps } from './index'

/**
 * 批量上报器（S9a spec §5.3）：攒到 20 条或 10 秒发一次，每批最多 50 条；
 * 发送失败的存本地（最多 200 条，超出丢最早的），下次上报时重发。服务端按事件 id 去重。
 */
const QUEUE_KEY = 'track.queue'
const CLIENT_KEY = 'track.client'
const BATCH = 20
const MAX_SEND = 50
const MAX_KEEP = 200
const DELAY_MS = 10_000

interface QueuedEvent {
  id: string
  event_name: string
  occurred_at: string
  client_id: string
  app: 'miniapp-customer' | 'miniapp-staff'
  page_id: string | null
  entry: string | null
  props: TrackProps
  app_version: string | null
}

function uuid4(): string {
  const h = '0123456789abcdef'
  let s = ''
  for (let i = 0; i < 32; i++) {
    let n = Math.floor(Math.random() * 16)
    if (i === 12) n = 4
    if (i === 16) n = (n & 0x3) | 0x8
    s += h[n]
  }
  return `${s.slice(0, 8)}-${s.slice(8, 12)}-${s.slice(12, 16)}-${s.slice(16, 20)}-${s.slice(20)}`
}

function clientId(): string {
  let id = storage.get<string>(CLIENT_KEY)
  if (!id) {
    id = uuid4()
    storage.set(CLIENT_KEY, id)
  }
  return id
}

export function createBatcher(log: boolean): TrackAdapter {
  let token: () => string | undefined = () => undefined
  let appVersion: string | null = null
  let page: string | null = null
  let queue: QueuedEvent[] = storage.get<QueuedEvent[]>(QUEUE_KEY) ?? []
  let timer: ReturnType<typeof setTimeout> | null = null
  let sending = false

  const save = () => storage.set(QUEUE_KEY, queue.slice(-MAX_KEEP))
  const schedule = () => {
    if (!timer) timer = setTimeout(() => void flush(), DELAY_MS)
  }

  async function flush(): Promise<void> {
    if (timer) clearTimeout(timer)
    timer = null
    if (sending || queue.length === 0) return
    sending = true
    const batch = queue.slice(0, MAX_SEND)
    try {
      const header: Record<string, string> = { 'Content-Type': 'application/json' }
      const t = token()
      if (t) header.Authorization = `Bearer ${t}`
      const res = await request('/api/v1/dat/track', { method: 'POST', data: { events: batch }, header })
      // 2xx 和 4xx（数据本身不合格）都不再重发；5xx、网络错误留着
      if (res.status < 500) {
        const sent = new Set(batch.map((e) => e.id))
        queue = queue.filter((e) => !sent.has(e.id))
        save()
      }
    } catch {
      // 网络失败：留在本地
    } finally {
      sending = false
    }
    if (queue.length > 0) schedule()
  }

  return {
    configure(opts) {
      token = opts.token
      appVersion = opts.appVersion ?? null
    },
    track(event: string, props: TrackProps = {}, ctx: TrackContext = {}) {
      const pageId = ctx.page_id ?? page
      if (event === 'page_view' && ctx.page_id) page = ctx.page_id
      if (log) console.info('[track]', event, pageId, props)
      queue.push({
        id: uuid4(),
        event_name: event,
        occurred_at: new Date().toISOString(),
        client_id: clientId(),
        app: pageId?.startsWith('S-') || pageId === 'AdminLogin' || pageId === 'Identity' ? 'miniapp-staff' : 'miniapp-customer',
        page_id: pageId,
        entry: ctx.entry ?? null,
        props,
        app_version: appVersion
      })
      if (queue.length > MAX_KEEP) queue = queue.slice(-MAX_KEEP)
      save()
      if (queue.length >= BATCH) void flush()
      else schedule()
    },
    flush
  }
}
