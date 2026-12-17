/**
 * 后端「来源说明」的显示（S22，纯函数，test/reasons.test.mjs）。
 * 系统发券（积分兑换、自动化运营）带 source_code + source_params，这里按码取模板翻译；
 * 手工发券的原因是店长录入的文字、旧券没有码，回退 tt(原文)。中文显示与后端 reason 逐字一致。
 * 参数里的奖励名、规则名是店长录入的业务数据，原样显示不翻译。
 */
import { t, translateError, tt } from '@boardgame/i18n'

export interface SourceLike {
  reason?: string | null
  source_code?: string | null
  source_params?: Record<string, unknown> | null
}

const str = (v: unknown): string => (v === undefined || v === null ? '' : String(v))

/** 券的来源 / 原因文字 */
export function couponSourceText(c: SourceLike): string {
  const p = c.source_params ?? {}
  if (c.source_code === 'POINTS_REDEEM') return t('积分兑换：{{name}}', { name: str(p.name) })
  if (c.source_code === 'AUTOMATION') return t('自动化：{{name}}', { name: str(p.name) })
  return tt(c.reason)
}

export interface RunLike {
  reason?: string | null
  reason_code?: string | null
}

/** 自动化执行记录的跳过原因：有错误码按码翻译，旧记录（没有码）回退翻译原文 */
export function runSkipReason(r: RunLike): string {
  const text = r.reason ?? ''
  return r.reason_code ? translateError(r.reason_code, text) : tt(text)
}
