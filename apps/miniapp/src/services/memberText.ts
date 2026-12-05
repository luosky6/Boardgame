/**
 * 会员权益与会员卡的展示文案（纯函数，test/member.test.mjs）。只做展示，不参与计费。
 */

export interface TimeRuleLike {
  mode?: 'FREE' | 'DISCOUNT' | 'NONE'
  rate_pct?: number | null
}
export interface BenefitLike {
  valid_days: number
  requires_student?: boolean
  time_rules?: Partial<Record<'WORKDAY' | 'HOLIDAY', { default?: TimeRuleLike; by_table_type?: Record<string, TimeRuleLike> }>>
  include_overtime?: boolean
  daily_limit?: number | null
  stackable?: boolean
}

const DAY_TEXT = { WORKDAY: '工作日', HOLIDAY: '周末节假日' } as const

/** 9 折、8.5 折 */
export function pctText(pct: number): string {
  return `${pct % 10 === 0 ? pct / 10 : (pct / 10).toFixed(1)} 折`
}

export function ruleText(rule: TimeRuleLike | undefined): string | null {
  if (!rule || !rule.mode || rule.mode === 'NONE') return null
  if (rule.mode === 'FREE') return '免时长费'
  return `时长费 ${pctText(rule.rate_pct ?? 100)}`
}

/** 权益摘要，例如 "有效 30 天 · 工作日免时长费 · 周末节假日时长费 8 折 · 每天限 1 人" */
export function benefitText(b: BenefitLike): string {
  const parts = [`有效 ${b.valid_days} 天`]
  for (const day of ['WORKDAY', 'HOLIDAY'] as const) {
    const r = b.time_rules?.[day]
    const main = ruleText(r?.default)
    const special = Object.keys(r?.by_table_type ?? {}).length > 0
    if (main) parts.push(`${DAY_TEXT[day]}${main}${special ? '（部分桌型另计）' : ''}`)
    else if (special) parts.push(`${DAY_TEXT[day]}部分桌型有优惠`)
  }
  if (parts.length === 1) parts.push('暂无时长优惠')
  if (b.include_overtime) parts.push('含加班时段')
  if (b.daily_limit) parts.push(`每天限 ${b.daily_limit} 人次`)
  if (b.requires_student) parts.push('需学生资格')
  return parts.join(' · ')
}

const STATE_TEXT: Record<string, string> = {
  VALID: '有效',
  NOT_STARTED: '未开始',
  EXPIRED: '已到期',
  SUSPENDED: '已停用',
  REFUNDED: '已退款'
}

export const membershipStateText = (state: string) => STATE_TEXT[state] ?? state

const LEDGER_TEXT: Record<string, string> = {
  TOPUP: '充值',
  BONUS: '充值赠送',
  SPEND: '消费',
  REFUND: '退款',
  REVERSAL: '调整'
}

export const ledgerTypeText = (type: string, bucket: string) =>
  `${LEDGER_TEXT[type] ?? type}${type === 'SPEND' || type === 'REVERSAL' ? `（${bucket === 'BONUS' ? '赠送' : '本金'}）` : ''}`

/** 默认学生资格有效期：本学年结束（8 月 31 日），已过则次年。日期按 YYYY-MM-DD。 */
export function defaultStudentValidTo(today: string): string {
  const year = Number(today.slice(0, 4))
  return today <= `${year}-08-31` ? `${year}-08-31` : `${year + 1}-08-31`
}
