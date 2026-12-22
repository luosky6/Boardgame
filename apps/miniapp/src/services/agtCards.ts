import { nav } from '@/adapters'
import { agt, type CardDecision } from '@/services/agt'
import { pageOf, viaOf } from '@/services/agtCardRule'
import { ApiError } from '@/services/api'
import { gam, placement } from '@/services/games'
import { ops, type CustomerTicketType } from '@/services/ops'

type P = Record<string, unknown>
const s = (v: unknown) => (v === null || v === undefined ? '' : String(v))

/**
 * 执行一张已确认的卡片（S27b，AGT-03）：调用该业务原有的接口。
 * 幂等键用卡片编号（重复确认、断网重试只执行一次），请求编号 `agtcard-<编号>` 进原接口的审计。
 */
export async function runCard(d: CardDecision): Promise<void> {
  const p = d.params as P
  const via = viaOf(d.card_id)
  switch (d.action) {
    case 'CALL_STAFF':
      await ops.call(s(p.type) as CustomerTicketType, via)
      return
    case 'WISH':
      await gam.wish(s(p.title_id), via)
      return
    case 'CLAIM_TICKET':
      await ops.claim(s(p.ticket_id), via)
      return
    case 'RESHELVE':
      await placement.reshelve((p.copy_ids as string[]) ?? [], via)
      return
    default:
      throw new ApiError(0, 'AGT_CARD_UNKNOWN', '')
  }
}

/** 点"确认"：核对卡片 → 打开页面或调用原接口 → 上报结果（只用于运行记录，失败不影响） */
export async function confirmAndRun(cardId: string): Promise<'OPENED' | 'DONE'> {
  const d = await agt.confirmCard(cardId)
  const page = pageOf(d)
  if (page) {
    agt.reportCard(cardId, true).catch(() => undefined)
    nav.to(page)
    return 'OPENED'
  }
  try {
    await runCard(d)
  } catch (e) {
    agt.reportCard(cardId, false, e instanceof ApiError ? e.code : 'ERROR').catch(() => undefined)
    throw e
  }
  agt.reportCard(cardId, true).catch(() => undefined)
  return 'DONE'
}
