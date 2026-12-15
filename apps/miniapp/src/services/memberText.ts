/**
 * 会员权益与会员卡的展示文案（纯函数，test/member.test.mjs）。只做展示，不参与计费。
 */

import { N_, t } from '@boardgame/i18n'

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

const DAY_TEXT = { WORKDAY: N_('工作日'), HOLIDAY: N_('周末节假日') } as const

/** 9 折、8.5 折 */
export function pctText(pct: number): string {
  return t('{{n}} 折', { n: pct % 10 === 0 ? pct / 10 : (pct / 10).toFixed(1) })
}

export function ruleText(rule: TimeRuleLike | undefined): string | null {
  if (!rule || !rule.mode || rule.mode === 'NONE') return null
  if (rule.mode === 'FREE') return t('免时长费')
  return t('时长费 {{rate}}', { rate: pctText(rule.rate_pct ?? 100) })
}

/** 权益摘要，例如 "有效 30 天 · 工作日免时长费 · 周末节假日时长费 8 折 · 每天限 1 人" */
export function benefitText(b: BenefitLike): string {
  const parts = [t('有效 {{count}} 天', { count: b.valid_days })]
  for (const day of ['WORKDAY', 'HOLIDAY'] as const) {
    const r = b.time_rules?.[day]
    const main = ruleText(r?.default)
    const special = Object.keys(r?.by_table_type ?? {}).length > 0
    const dayName = t(DAY_TEXT[day])
    if (main) {
      const rule = t('{{day}}{{rule}}', { day: dayName, rule: main })
      parts.push(special ? t('{{rule}}（部分桌型另计）', { rule }) : rule)
    } else if (special) parts.push(t('{{day}}部分桌型有优惠', { day: dayName }))
  }
  if (parts.length === 1) parts.push(t('暂无时长优惠'))
  if (b.include_overtime) parts.push(t('含加班时段'))
  if (b.daily_limit) parts.push(t('每天限 {{n}} 人次', { n: b.daily_limit }))
  if (b.requires_student) parts.push(t('需学生资格'))
  return parts.join(' · ')
}

const STATE_TEXT: Record<string, string> = {
  VALID: N_('有效'),
  NOT_STARTED: N_('未开始'),
  EXPIRED: N_('已到期'),
  SUSPENDED: N_('已停用'),
  REFUNDED: N_('已退款')
}

export const membershipStateText = (state: string) => (STATE_TEXT[state] ? t(STATE_TEXT[state]) : state)

const LEDGER_TEXT: Record<string, string> = {
  TOPUP: N_('充值'),
  BONUS: N_('充值赠送'),
  SPEND: N_('消费'),
  REFUND: N_('退款'),
  REVERSAL: N_('调整')
}

export const ledgerTypeText = (type: string, bucket: string) => {
  const name = LEDGER_TEXT[type] ? t(LEDGER_TEXT[type]) : type
  if (type !== 'SPEND' && type !== 'REVERSAL') return name
  return t('{{type}}（{{bucket}}）', { type: name, bucket: bucket === 'BONUS' ? t('赠送') : t('本金') })
}

/** 默认学生资格有效期：本学年结束（8 月 31 日），已过则次年。日期按 YYYY-MM-DD。 */
export function defaultStudentValidTo(today: string): string {
  const year = Number(today.slice(0, 4))
  return today <= `${year}-08-31` ? `${year}-08-31` : `${year + 1}-08-31`
}
