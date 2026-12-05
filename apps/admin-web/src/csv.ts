/**
 * 对账账单 CSV 解析（S5d spec §4.1）。只做格式校验和元 → 分换算，比对在后端。
 * 微信：`类型,单号,金额`（类型为 支付 / 退款）；团购：`券码,结算价`。
 */

export type ReconKind = 'PAY' | 'REFUND' | 'VOUCHER'
export interface ReconRow {
  kind: ReconKind
  ref: string
  amount_fen: number
}
export type ParseResult = { rows: ReconRow[] } | { error: string }

export const MAX_ROWS = 5000
export const TEMPLATES = {
  WECHAT: '类型,单号,金额\n支付,示例商户订单号,60.00\n退款,示例退款单号,10.00\n',
  VOUCHER: '券码,结算价\nAB12CD34,42.00\n'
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
  const expected = channel === 'WECHAT' ? '类型,单号,金额' : '券码,结算价'
  if (header !== expected) return { error: `第 1 行表头应为“${expected}”` }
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
      if (c.length !== 3) return { error: `第 ${no} 行应有 3 列` }
      if (c[0] !== '支付' && c[0] !== '退款') return { error: `第 ${no} 行类型应为“支付”或“退款”` }
      kind = c[0] === '支付' ? 'PAY' : 'REFUND'
      ;[, ref, amount] = c
    } else {
      if (c.length !== 2) return { error: `第 ${no} 行应有 2 列` }
      kind = 'VOUCHER'
      ;[ref, amount] = c
      ref = ref.replace(/\s+/g, '').toUpperCase()
    }
    if (!ref || ref.length > 64) return { error: `第 ${no} 行单号为空或太长` }
    const fen = toFen(amount)
    if (fen === null) return { error: `第 ${no} 行金额格式不对（元，最多两位小数）` }
    const key = `${kind}:${ref}`
    if (seen.has(key)) return { error: `第 ${no} 行单号重复（${ref}）` }
    seen.add(key)
    rows.push({ kind, ref, amount_fen: fen })
    if (rows.length > MAX_ROWS) return { error: `一次最多 ${MAX_ROWS} 行` }
  }
  return { rows }
}
