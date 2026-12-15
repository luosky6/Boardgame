/**
 * 桌游库首页文字（S16 spec §2、§3）：预计发货、到店、首页展示的标题与依据行。纯函数，便于单元测试。
 * 类型写成结构类型，不引用接口生成的类型（node --test 直接跑这个文件）。
 */

import { getLang, t } from '@boardgame/i18n'

export type Arrival = 'ARRIVED' | 'CROWDFUNDING' | 'IN_TRANSIT'
export type Strategy = 'PLAYS' | 'POPULAR' | 'RATING' | 'MANUAL'

interface ArrivalInfo {
  arrival_status?: Arrival
  ship_on?: string | null
  ship_precision?: 'MONTH' | 'DAY' | null
}

export { ARRIVAL as ARRIVAL_BADGE } from '@boardgame/labels'

const ymd = (iso: string) => iso.split('-').map(Number) as [number, number, number]

/** 预计发货：到日「预计 2027 年 3 月 15 日发货」（窄卡片「预计 2027/3/15 发货」）；到月「预计 2027 年 3 月发货」（窄卡片「预计 2027/3 发货」）；在路上「已发货，快到了」 */
export function shipText(info: ArrivalInfo, narrow = false): string {
  if (info.arrival_status === 'IN_TRANSIT') return t('已发货，快到了')
  if (info.arrival_status !== 'CROWDFUNDING') return ''
  if (!info.ship_on || !info.ship_precision) return narrow ? t('发货时间待定') : t('众筹中，发货时间待定')
  const [y, m, d] = ymd(info.ship_on)
  // 中文月日不补零；其它语言按 ISO 样式补零，保证 2027/03/15 这类格式统一
  const pad = (n: number): number | string => (getLang() === 'zh' ? n : String(n).padStart(2, '0'))
  if (info.ship_precision === 'MONTH')
    return narrow ? t('预计 {{y}}/{{m}} 发货', { y, m: pad(m) }) : t('预计 {{y}} 年 {{m}} 月发货', { y, m: pad(m) })
  return narrow
    ? t('预计 {{y}}/{{m}}/{{d}} 发货', { y, m: pad(m), d: pad(d) })
    : t('预计 {{y}} 年 {{m}} 月 {{d}} 日发货', { y, m: pad(m), d: pad(d) })
}

/** 最新到店卡片：「12/05 到店 · 2 盒可用」 */
export function arrivedText(info: { arrived_on?: string | null; available_count: number }): string {
  const parts: string[] = []
  if (info.arrived_on) {
    const [, m, d] = ymd(info.arrived_on)
    parts.push(t('{{date}} 到店', { date: `${String(m).padStart(2, '0')}/${String(d).padStart(2, '0')}` }))
  }
  parts.push(info.available_count > 0 ? t('{{n}} 盒可用', { n: info.available_count }) : t('暂无可用'))
  return parts.join(' · ')
}

/** 首页展示段的标题和副标题 */
export function showcaseHeading(strategy: Strategy, windowDays: number): { title: string; sub: string } {
  switch (strategy) {
    case 'POPULAR':
      return { title: t('人气桌游'), sub: t('近 {{days}} 天想玩和游玩次数综合排序', { days: windowDays }) }
    case 'RATING':
      return { title: t('高分桌游'), sub: t('按顾客评分排序') }
    case 'MANUAL':
      return { title: t('店长推荐'), sub: t('店长精选') }
    default:
      return { title: t('热门桌游'), sub: t('近 {{days}} 天游玩次数最多', { days: windowDays }) }
  }
}

/** 首页展示卡片的依据行 */
export function metricText(
  item: { pinned?: boolean; plays?: number; wishers?: number; title: { rating_avg?: number | null } },
  strategy: Strategy,
  windowDays: number
): string {
  if (item.pinned || strategy === 'MANUAL') return t('店长推荐')
  if (strategy === 'RATING') return item.title.rating_avg != null ? t('评分 {{score}}', { score: item.title.rating_avg.toFixed(1) }) : ''
  if (strategy === 'POPULAR' && item.wishers) return t('{{n}} 人想玩', { n: item.wishers })
  return t('近 {{d}}玩了 {{n}} 次', { d: t('{{days}} 天', { days: windowDays }), n: item.plays ?? 0 })
}

/** 评分人数不足 3 人时不显示平均分 */
export function ratingText(r: { avg?: number | null; count?: number }): string {
  if (!r.count) return t('还没有评分')
  if (r.avg == null) return t('评分人数不足（{{n}} 人）', { n: r.count })
  return t('{{score}} 分 · {{n}} 人评分', { score: r.avg.toFixed(1), n: r.count })
}
