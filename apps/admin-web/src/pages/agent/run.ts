/**
 * 工作台和后端的交互（S27d）：读一轮的实时事件、执行确认过的卡片、上传文件。
 * 实时事件要带登录头，所以用 fetch 读流，不用 EventSource；断开后带 after 重连。
 */
import { api, ApiError, errorText, getToken, unwrap } from '../../api'
import { CONFIG_BASE } from '../../config-base'
import type { Schemas } from '../../api'
import { parseSse, type LiveEvent } from './model'
import type { RuleBuildIn } from './rulekb'
import type { RuleSourceIn, SourceResults } from './sources'

const origin = () => window.location.origin

function authHeaders(): Record<string, string> {
  const token = getToken()
  return token ? { Authorization: `Bearer ${token}` } : {}
}

/** 读一轮的事件直到 done；连接断了自动带 after 重连（最多 5 次） */
export async function followTurn(
  turnId: string,
  after: () => number,
  onEvent: (e: LiveEvent) => void,
  signal: AbortSignal
): Promise<void> {
  for (let attempt = 0; attempt < 5 && !signal.aborted; attempt++) {
    try {
      const r = await fetch(`${origin()}/api/v1/agt/wb/turns/${turnId}/events?after=${after()}`, {
        headers: authHeaders(),
        signal
      })
      if (!r.ok || !r.body) throw new Error(`HTTP ${r.status}`)
      const reader = r.body.pipeThrough(new TextDecoderStream()).getReader()
      let buf = ''
      for (;;) {
        const { value, done } = await reader.read()
        if (done) break
        const { events, rest } = parseSse(buf + value)
        buf = rest
        for (const e of events) {
          onEvent(e)
          if (e.type === 'done') return
        }
      }
    } catch (e) {
      if (signal.aborted) return
      if (e instanceof Error && e.message.startsWith('HTTP 4')) throw e
    }
    await new Promise((ok) => setTimeout(ok, 1000 * (attempt + 1)))
  }
}

type PurchaseOrder = Schemas['PurchaseOrderIn']
type PurchaseResult = Schemas['PurchaseOrderOut']
type Params = Record<string, unknown>
/** 店长在卡片上核对、改过的内容 */
export type CardInput = { order?: PurchaseOrder; sources?: RuleSourceIn[]; build?: RuleBuildIn }
type CardResult = { order?: PurchaseResult; sources?: SourceResults; job?: Schemas['WbJobOut'] }

/** 确认过的卡片：用卡片编号作幂等键调用原接口（原接口写审计），再上报结果 */
export async function executeCard(cardId: string, input: CardInput = {}): Promise<CardResult> {
  const d = await unwrap(api.POST('/api/v1/agt/cards/{card_id}/confirm', { params: { path: { card_id: cardId } } }))
  const headers = { 'Idempotency-Key': cardId, 'X-Request-ID': `agtcard-${cardId}` }
  const p = d.params as Params
  let ok = true
  let code: string | null = null
  try {
    if (d.action === 'PURCHASE') return { order: await enterOrder(input.order, headers) }
    if (d.action === 'RULE_KB') {
      if (!input.build) throw new ApiError(400, 'AGT_CARD_UNKNOWN', 'RULE_KB')
      return { job: await unwrap(api.POST('/api/v1/agt/wb/rule-builds', { body: input.build, headers })) }
    }
    if (d.action === 'RULE_SOURCES') {
      const sources = await saveSources(input.sources ?? [], cardId, headers)
      if (Object.values(sources).some((r) => !r.ok)) {
        ok = false
        code = 'RUL_SOURCE_PARTIAL'
      }
      return { sources }
    }
    await run(d.action, p, headers)
    return {}
  } catch (e) {
    ok = false
    code = e instanceof ApiError ? e.code : 'ERROR'
    throw e
  } finally {
    await api.POST('/api/v1/agt/cards/{card_id}/result', { params: { path: { card_id: cardId } }, body: { ok, code } })
  }
}

/** 逐个保存规则来源（S27f）：一个失败不影响别的；同一网址重复提交返回已有的那份 */
async function saveSources(list: RuleSourceIn[], cardId: string, headers: Record<string, string>): Promise<SourceResults> {
  const out: SourceResults = {}
  for (const [i, body] of list.entries()) {
    try {
      await unwrap(api.POST('/api/v1/rul/sources', { body, headers: { ...headers, 'Idempotency-Key': `${cardId}-${i}` } }))
      out[body.url] = { ok: true }
    } catch (e) {
      out[body.url] = { ok: false, error: errorText(e) }
    }
  }
  return out
}

/** 整单入库（S27e）：内容是店长在卡片上核对、改过的 */
async function enterOrder(order: PurchaseOrder | undefined, headers: Record<string, string>): Promise<PurchaseResult> {
  if (!order) throw new ApiError(400, 'AGT_CARD_UNKNOWN', 'PURCHASE')
  return await unwrap(api.POST('/api/v1/gam/purchase-orders', { body: order, headers }))
}

async function run(action: string, p: Params, headers: Record<string, string>): Promise<void> {
  const id = (k: string) => String(p[k])
  switch (action) {
    case 'CONFIG': {
      const body = p.after as never
      const path = String(p.path)
      headers = { ...headers, [CONFIG_BASE]: '' } // 确认卡片时后端已经比较过改前的内容
      if (path === '/agt/settings') await unwrap(api.PUT('/api/v1/agt/settings', { body, headers }))
      else if (path === '/rul/settings') await unwrap(api.PUT('/api/v1/rul/settings', { body, headers }))
      else if (path === '/rul/basic/settings') await unwrap(api.PUT('/api/v1/rul/basic/settings', { body, headers }))
      else if (path === '/plt/llm-price') await unwrap(api.PUT('/api/v1/plt/llm-price', { body, headers }))
      else if (path === '/rsv/settings') await unwrap(api.PUT('/api/v1/rsv/settings', { body, headers }))
      else if (path === '/ops/settings') await unwrap(api.PUT('/api/v1/ops/settings', { body, headers }))
      else throw new ApiError(400, 'AGT_CARD_UNKNOWN', path)
      return
    }
    case 'PRICING_DRAFT':
      await unwrap(api.POST('/api/v1/txn/pricing-versions', { body: p as never, headers }))
      return
    case 'ASSIGN_TICKET':
      await unwrap(
        api.POST('/api/v1/ops/tickets/{ticket_id}/assign', {
          params: { path: { ticket_id: id('ticket_id') } },
          body: { staff_id: id('staff_id') },
          headers
        })
      )
      return
    case 'COMPLETE_TICKET':
      await unwrap(api.POST('/api/v1/ops/tickets/{ticket_id}/complete', { params: { path: { ticket_id: id('ticket_id') } }, headers }))
      return
    case 'CLAIM_TICKET':
      await unwrap(api.POST('/api/v1/ops/tickets/{ticket_id}/claim', { params: { path: { ticket_id: id('ticket_id') } }, headers }))
      return
    case 'DISMISS_EXCEPTION':
      await unwrap(
        api.POST('/api/v1/ops/exceptions/{case_id}/dismiss', {
          params: { path: { case_id: id('case_id') } },
          body: { reason: String(p.reason) },
          headers
        })
      )
      return
    case 'RESHELVE':
      await unwrap(api.POST('/api/v1/gam/copies/reshelve', { body: { copy_ids: p.copy_ids as string[] }, headers }))
      return
    default:
      throw new ApiError(400, 'AGT_CARD_UNKNOWN', action)
  }
}

/** 上传：请求体就是文件本身，文件名放在查询参数 */
export async function uploadFile(sessionId: string, file: File): Promise<void> {
  const r = await fetch(`${origin()}/api/v1/agt/wb/sessions/${sessionId}/files?name=${encodeURIComponent(file.name)}`, {
    method: 'POST',
    headers: { ...authHeaders(), 'Content-Type': 'application/octet-stream' },
    body: file
  })
  if (!r.ok) {
    const e = (await r.json().catch(() => ({}))) as { code?: string; message?: string }
    throw new ApiError(r.status, e.code ?? `HTTP_${r.status}`, e.message ?? `HTTP ${r.status}`)
  }
}

export const downloadUrl = (fileId: string) => `${origin()}/api/v1/agt/wb/files/${fileId}`

/** 下载要带登录头：取成 blob 再打开 */
export const openFile = (fileId: string, name: string) => saveAs(downloadUrl(fileId), name)
export const openRuleFile = (id: string, name: string) => saveAs(`${origin()}/api/v1/rul/sources/${id}/file`, name)

async function saveAs(from: string, name: string): Promise<void> {
  const r = await fetch(from, { headers: authHeaders() })
  if (!r.ok) throw new ApiError(r.status, `HTTP_${r.status}`, `HTTP ${r.status}`)
  const url = URL.createObjectURL(await r.blob())
  const a = document.createElement('a')
  a.href = url
  a.download = name
  a.click()
  setTimeout(() => URL.revokeObjectURL(url), 10_000)
}
