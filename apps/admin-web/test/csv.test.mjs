// S5d-T04：对账 CSV 解析（纯函数）。
import assert from 'node:assert/strict'
import { test } from 'node:test'
import { parseReconCsv, TEMPLATES } from '../src/csv.ts'

test('微信模板解析为支付与退款，金额换成分', () => {
  assert.deepEqual(parseReconCsv(TEMPLATES.WECHAT, 'WECHAT'), {
    rows: [
      { kind: 'PAY', ref: '示例商户订单号', amount_fen: 6000 },
      { kind: 'REFUND', ref: '示例退款单号', amount_fen: 1000 }
    ]
  })
})

test('团购券码规范化为大写去空格；带 BOM 和 CRLF', () => {
  const out = parseReconCsv('﻿券码,结算价\r\nab12 cd,42.5\r\n\r\n', 'VOUCHER')
  assert.deepEqual(out, { rows: [{ kind: 'VOUCHER', ref: 'AB12CD', amount_fen: 4250 }] })
})

test('表头、类型、金额、重复都给出行号', () => {
  assert.match(parseReconCsv('单号,金额\n', 'WECHAT').error, /第 1 行表头/)
  assert.match(parseReconCsv('类型,单号,金额\n付款,a,1\n', 'WECHAT').error, /第 2 行类型/)
  assert.match(parseReconCsv('类型,单号,金额\n支付,a,1.234\n', 'WECHAT').error, /第 2 行金额/)
  assert.match(parseReconCsv('类型,单号,金额\n支付,a,1\n支付,a,2\n', 'WECHAT').error, /第 3 行单号重复/)
  // 同一单号的支付和退款可以同时出现
  assert.equal(parseReconCsv('类型,单号,金额\n支付,a,1\n退款,a,1\n', 'WECHAT').rows.length, 2)
})
