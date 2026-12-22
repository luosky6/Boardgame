// S28d-AC-06：支付结果页轮询到这笔支付过期后 90 秒，不再固定 6 分钟。
import assert from 'node:assert/strict'
import { test } from 'node:test'
import { clockOffset, keepPolling } from '../src/services/timer.ts'

const T = Date.parse('2026-12-22T10:00:00Z')
const MIN = 60_000

test('轮询到过期时间 + 90 秒', () => {
  const exp = new Date(T + 10 * MIN).toISOString()
  assert.equal(keepPolling(exp, T, T + 7 * MIN), true)
  assert.equal(keepPolling(exp, T, T + 11 * MIN), true)
  assert.equal(keepPolling(exp, T, T + 11.5 * MIN), false)
})

test('还没拿到支付信息时最多试 6 分钟', () => {
  assert.equal(keepPolling(undefined, T, T + 5 * MIN), true)
  assert.equal(keepPolling(null, T, T + 6 * MIN), false)
})

test('手机时间不准时按服务端时间算', () => {
  const phone = T + 60 * MIN // 手机快一小时
  const offset = clockOffset(new Date(T).toISOString(), phone)
  assert.equal(keepPolling(new Date(T + 5 * MIN).toISOString(), phone, phone + offset), true)
})
