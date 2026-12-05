// S5a-T06/T07：金额换算与报价倒计时（纯函数）。
import assert from 'node:assert/strict'
import { test } from 'node:test'
import { fenToYuan, remainText, yuan, yuanToFen } from '../src/services/money.ts'

test('分转元', () => {
  assert.equal(fenToYuan(0), '0.00')
  assert.equal(fenToYuan(5), '0.05')
  assert.equal(fenToYuan(1250), '12.50')
  assert.equal(fenToYuan(-200), '-2.00')
  assert.equal(yuan(100000), '¥1000.00')
  assert.equal(yuan(-18091), '-¥180.91')
})

test('元转分：最多两位小数，无浮点误差', () => {
  assert.equal(yuanToFen('12'), 1200)
  assert.equal(yuanToFen('12.5'), 1250)
  assert.equal(yuanToFen(' 0.29 '), 29) // 0.29 * 100 = 28.999… 的坑
  assert.equal(yuanToFen('19.99'), 1999)
  assert.equal(yuanToFen('12.'), 1200)
  for (const bad of ['', '-1', '1.234', 'abc', '1e3', '.5']) assert.equal(yuanToFen(bad), null)
})

test('报价倒计时', () => {
  const now = Date.parse('2026-12-05T10:00:00Z')
  assert.equal(remainText('2026-12-05T10:09:05Z', now), '9:05')
  assert.equal(remainText('2026-12-05T10:00:00Z', now), null)
  assert.equal(remainText(null, now), null)
})
