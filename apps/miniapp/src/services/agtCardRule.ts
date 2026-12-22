/**
 * 门店助手卡片的纯规则（S27b，AGT-03），不依赖平台，供 node 单元测试直接引用。
 * 页面路径与 routes.ts 的 C03Game、ReserveNew 一致（scripts 测试里核对）。
 */

export interface CardPlan {
  action: string
  params: Record<string, unknown>
}

const s = (v: unknown) => (v === null || v === undefined ? '' : String(v))

export const GAME_PAGE = '/customer/C03Game/index'
export const RESERVE_PAGE = '/customer/ReserveNew/index'

/** 打开页面类卡片要去的页面（只跳转并预填，在那个页面上完成）；不是页面类返回 null */
export function pageOf(d: CardPlan): string | null {
  const p = d.params
  if (d.action === 'OPEN_GAME') return `${GAME_PAGE}?id=${encodeURIComponent(s(p.title_id))}`
  if (d.action === 'OPEN_RESERVE') {
    const q = [p.date && `date=${encodeURIComponent(s(p.date))}`, p.time && `time=${encodeURIComponent(s(p.time))}`, p.size && `size=${encodeURIComponent(s(p.size))}`].filter(Boolean)
    return `${RESERVE_PAGE}${q.length ? `?${q.join('&')}` : ''}`
  }
  return null
}

/** 调原接口时的幂等键和请求编号：幂等键就是卡片编号，重复确认只执行一次 */
export const viaOf = (cardId: string) => ({ idempotencyKey: cardId, requestId: `agtcard-${cardId}` })
