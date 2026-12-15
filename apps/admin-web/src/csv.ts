/**
 * 对账账单 CSV 解析（S5d spec §4.1）。只做格式校验和元 → 分换算，比对在后端。
 * 微信：`类型,单号,金额`（类型为 支付 / 退款）；团购：`券码,结算价`。
 */

import { t } from '@boardgame/i18n'

export type ReconKind = 'PAY' | 'REFUND' | 'VOUCHER'
export interface ReconRow {
  kind: ReconKind
  ref: string
  amount_fen: number
}
export type ParseResult = { rows: ReconRow[] } | { error: string }

export const MAX_ROWS = 5000
export const TEMPLATES = {
  WECHAT: '类型,单号,金额\n支付,示例商户订单号,60.00\n退款,示例退款单号,10.00\n', // i18n-exempt 对账文件格式固定为中文表头
  VOUCHER: '券码,结算价\nAB12CD34,42.00\n' // i18n-exempt 对账文件格式固定为中文表头
} as const

/** 元 → 分：非负、最多两位小数（不用浮点乘法） */
function toFen(text: string): number | null {
  const m = /^(\d{1,8})(?:\.(\d{1,2}))?$/.exec(text.trim())
  if (!m) return null
  return Number(m[1]) * 100 + Number((m[2] ?? '').padEnd(2, '0'))
}

function cells(line: string): string[] {
  return line.split(',').map((c) => c.trim().replace(/^"(.*)"$/, '$1'))
}

export function parseReconCsv(text: string, channel: 'WECHAT' | 'VOUCHER'): ParseResult {
  const lines = text
    .replace(/^﻿/, '')
    .split(/\r?\n/)
    .map((l) => l.trim())
  const header = cells(lines[0] ?? '').join(',')
  const expected = channel === 'WECHAT' ? '类型,单号,金额' : '券码,结算价' // i18n-exempt 解析要认中文列名
  if (header !== expected) return { error: t('第 1 行表头应为“{{expected}}”', { expected }) }
  const rows: ReconRow[] = []
  const seen = new Set<string>()
  for (let i = 1; i < lines.length; i++) {
    if (!lines[i]) continue
    const no = i + 1
    const c = cells(lines[i])
    let kind: ReconKind
    let ref: string
    let amount: string
    if (channel === 'WECHAT') {
      if (c.length !== 3) return { error: t('第 {{no}} 行应有 3 列', { no }) }
      const type = c[0].toLowerCase()
      const isPay = type === '支付' || type === 'payment' || type === '支払い' // i18n-exempt 解析认中文、英文、日文类型值
      const isRefund = type === '退款' || type === 'refund' || type === '返金' // i18n-exempt 同上
      if (!isPay && !isRefund) return { error: t('第 {{no}} 行类型应为“支付”或“退款”', { no }) }
      kind = isPay ? 'PAY' : 'REFUND'
      ;[, ref, amount] = c
    } else {
      if (c.length !== 2) return { error: t('第 {{no}} 行应有 2 列', { no }) }
      kind = 'VOUCHER'
      ;[ref, amount] = c
      ref = ref.replace(/\s+/g, '').toUpperCase()
    }
    if (!ref || ref.length > 64) return { error: t('第 {{no}} 行单号为空或太长', { no }) }
    const fen = toFen(amount)
    if (fen === null) return { error: t('第 {{no}} 行金额格式不对（元，最多两位小数）', { no }) }
    const key = `${kind}:${ref}`
    if (seen.has(key)) return { error: t('第 {{no}} 行单号重复（{{ref}}）', { no, ref }) }
    seen.add(key)
    rows.push({ kind, ref, amount_fen: fen })
    if (rows.length > MAX_ROWS) return { error: t('一次最多 {{max}} 行', { max: MAX_ROWS }) }
  }
  return { rows }
}
