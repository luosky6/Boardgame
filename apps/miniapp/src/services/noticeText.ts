/**
 * 店员站内通知的显示文字（S22）：后端返回模板码 template + payload（type、table_code）和中文 title，
 * 前端按模板码 + 参数拼，随界面语言翻译；未知模板码回退显示 tt(title)。纯函数，便于单元测试。
 */

import { t, tt } from '@boardgame/i18n'
import { dictLabel, type DictType } from '@boardgame/labels'

interface NoticeLike {
  template: string
  title: string
  payload?: Record<string, unknown> | null
}

/** 字典里没有的类型（更新的后端）用通称，不把键值露给店员 */
function typeText(dict: DictType, type: unknown, fallback: string): string {
  const v = typeof type === 'string' ? type : ''
  const name = dictLabel(dict, v)
  return name && name !== v ? name : fallback
}

/** 「桌号 + 空格」，没有桌号时为空 */
function where(payload: Record<string, unknown> | null | undefined): string {
  const code = payload?.table_code
  return code ? `${code} ` : ''
}

export function noticeText(n: NoticeLike): string {
  const p = n.payload
  switch (n.template) {
    case 'TICKET_CREATED':
      return `${where(p)}${typeText('ops.ticket_type', p?.type, t('工单'))}`
    case 'TICKET_ASSIGNED':
      return t('指派给你：{{text}}', { text: `${where(p)}${typeText('ops.ticket_type', p?.type, t('工单'))}` })
    case 'EXCEPTION_RAISED':
      return t('异常：{{text}}', { text: `${where(p)}${typeText('ops.exception_type', p?.type, t('异常'))}` })
    case 'HANDOVER_CREATED':
      return t('交班：等待接班')
    case 'HANDOVER_ACKNOWLEDGED':
      return t('已有人接班')
    default:
      return tt(n.title)
  }
}

/** 点通知跳到哪：工单 → 工单页签；异常 → 异常页签；交班 → 交接班页；其他不跳 */
export function noticeTarget(template: string): 'tickets' | 'exceptions' | 'handover' | undefined {
  if (template.startsWith('EXCEPTION')) return 'exceptions'
  if (template.startsWith('TICKET')) return 'tickets'
  if (template.startsWith('HANDOVER')) return 'handover'
  return undefined
}
