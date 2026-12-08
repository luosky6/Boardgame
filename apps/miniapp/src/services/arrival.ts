/**
 * 桌游库首页文字（S16 spec §2、§3）：预计发货、到店、首页展示的标题与依据行。纯函数，便于单元测试。
 * 类型写成结构类型，不引用接口生成的类型（node --test 直接跑这个文件）。
 */

export type Arrival = 'ARRIVED' | 'CROWDFUNDING' | 'IN_TRANSIT'
export type Strategy = 'PLAYS' | 'POPULAR' | 'RATING' | 'MANUAL'

interface ArrivalInfo {
  arrival_status?: Arrival
  ship_on?: string | null
  ship_precision?: 'MONTH' | 'DAY' | null
}

export const ARRIVAL_BADGE: Record<Arrival, string> = { ARRIVED: '已到店', CROWDFUNDING: '众筹中', IN_TRANSIT: '在路上' }

const ymd = (iso: string) => iso.split('-').map(Number) as [number, number, number]

/** 预计发货：到日「预计 2027 年 3 月 15 日发货」（窄卡片「预计 2027/3/15 发货」）；到月「预计 2027 年 3 月发货」（窄卡片「预计 2027/3 发货」）；在路上「已发货，快到了」 */
export function shipText(t: ArrivalInfo, narrow = false): string {
  if (t.arrival_status === 'IN_TRANSIT') return '已发货，快到了'
  if (t.arrival_status !== 'CROWDFUNDING') return ''
  if (!t.ship_on || !t.ship_precision) return narrow ? '发货时间待定' : '众筹中，发货时间待定'
  const [y, m, d] = ymd(t.ship_on)
  if (t.ship_precision === 'MONTH') return narrow ? `预计 ${y}/${m} 发货` : `预计 ${y} 年 ${m} 月发货`
  return narrow ? `预计 ${y}/${m}/${d} 发货` : `预计 ${y} 年 ${m} 月 ${d} 日发货`
}

/** 最新到店卡片：「12/05 到店 · 2 盒可用」 */
export function arrivedText(t: { arrived_on?: string | null; available_count: number }): string {
  const parts: string[] = []
  if (t.arrived_on) {
    const [, m, d] = ymd(t.arrived_on)
    parts.push(`${String(m).padStart(2, '0')}/${String(d).padStart(2, '0')} 到店`)
  }
  parts.push(t.available_count > 0 ? `${t.available_count} 盒可用` : '暂无可用')
  return parts.join(' · ')
}

/** 首页展示段的标题和副标题 */
export function showcaseHeading(strategy: Strategy, windowDays: number): { title: string; sub: string } {
  switch (strategy) {
    case 'POPULAR':
      return { title: '人气桌游', sub: `近 ${windowDays} 天想玩和游玩次数综合排序` }
    case 'RATING':
      return { title: '高分桌游', sub: '按顾客评分排序' }
    case 'MANUAL':
      return { title: '店长推荐', sub: '店长精选' }
    default:
      return { title: '热门桌游', sub: `近 ${windowDays} 天游玩次数最多` }
  }
}

/** 首页展示卡片的依据行 */
export function metricText(
  item: { pinned?: boolean; plays?: number; wishers?: number; title: { rating_avg?: number | null } },
  strategy: Strategy,
  windowDays: number
): string {
  if (item.pinned || strategy === 'MANUAL') return '店长推荐'
  if (strategy === 'RATING') return item.title.rating_avg != null ? `评分 ${item.title.rating_avg.toFixed(1)}` : ''
  if (strategy === 'POPULAR' && item.wishers) return `${item.wishers} 人想玩`
  return `近 ${windowDays} 天玩了 ${item.plays ?? 0} 次`
}

/** 评分人数不足 3 人时不显示平均分 */
export function ratingText(r: { avg?: number | null; count?: number }): string {
  if (!r.count) return '还没有评分'
  if (r.avg == null) return `评分人数不足（${r.count} 人）`
  return `${r.avg.toFixed(1)} 分 · ${r.count} 人评分`
}
