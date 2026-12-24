/** 规则回答的显示文字（纯函数，test/rule-text.test.mjs）：没有答案时的说明、等待提示、外文原文的标记。 */
import { N_, t } from '@boardgame/i18n'
import type { components } from '@boardgame/api-client'

type Message = Pick<components['schemas']['RuleMessageOut'], 'result' | 'conclusion' | 'answer' | 'cites'>
type Original = components['schemas']['RuleEntry']['original']

/** 后端只给结果码，文字按界面语言和使用者显示，不显示模型写的内容 */
const FIXED: Record<string, [title: string, customer: string, staff: string]> = {
  NOT_IN_RULES: [N_('规则书未作说明'), N_('可与同桌事先约定，或由店员协助确认。'), N_('可与顾客协商约定。')],
  UNCLEAR: [N_('规则书没有明确规定'), N_('可由店员协助约定。'), N_('可与顾客协商约定。')],
  OFF_TOPIC: [N_('仅解答当前桌游的规则'), N_('其他事宜可联系店员。'), N_('请换一个规则问题。')],
  TEACH: [N_('可由店员教学'), N_('讲解期间，可随时在此查询细则。'), N_('具体规则可在此查询。')],
  UNSURE: [N_('两次核对的结果不一样'), N_('为免答错，这里不给结论。可先看查到的规则条目，再请店员一起确认。'), N_('为免答错，这里不给结论。请对照查到的规则条目后再答复顾客。')],
  ERROR: [N_('暂时无法回答'), N_('请稍后再试，或联系店员。'), N_('请稍后再试。')]
}
/** 两次核对不一致，又没有对得上原文的依据 */
const NO_BASIS: [customer: string, staff: string] = [N_('为免答错，这里不给结论，请店员一起确认。'), N_('为免答错，这里不给结论，请查阅规则书后再答复顾客。')]

export interface RuleText {
  /** 没有给出答案：只显示说明，不能评价 */
  fixed: boolean
  title: string
  text: string
}
export function ruleText(m: Message, staff: boolean): RuleText {
  const f = m.result ? FIXED[m.result] : undefined
  if (!f) return { fixed: false, title: m.conclusion, text: m.answer }
  const [title, customer, own] = f
  const body = m.result === 'UNSURE' && !m.cites.length ? NO_BASIS[staff ? 1 : 0] : staff ? own : customer
  return { fixed: true, title: t(title), text: t(body) }
}

/** 能打开规则条目：有答案的，或两次不一致时给出的依据 */
export const hasEntries = (m: Message): boolean => m.cites.length > 0 && (m.result === 'ANSWERED' || m.result === 'UNSURE')

/** 等待时的提示；slow = 等了好几秒，说明为什么慢（规则要再核对一遍，或门店助手要查几样东西） */
export const waitText = (rules: boolean, slow: boolean): string[] =>
  rules
    ? [t('正在查阅规则书'), ...(slow ? [t('复杂的问题会再核对一遍，可能需要半分钟')] : [])]
    : [t('正在查询'), ...(slow ? [t('问题较复杂，可能需要几十秒')] : [])]

/** 条目的来历（S31）；没标的不显示 */
const ORIGIN: Record<string, string> = { ORIGINAL: N_('规则原文'), TRANSCRIBED: N_('根据规则书图示整理'), EDITED: N_('根据规则书整理，不是原文') }
export const originText = (o: components['schemas']['RuleEntry']['origin']): string => (o ? t(ORIGIN[o]) : '')

export const originalText = (o: Original): string => (o === 'EN' ? t('英文原文') : o === 'OTHER' ? t('外文原文') : '')
