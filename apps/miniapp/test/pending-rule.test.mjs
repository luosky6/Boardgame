// S37：没收到响应的写操作，重试沿用原来的键和内容（AC-03~06、09）
import assert from 'node:assert/strict'
import { test } from 'node:test'
import { createPending, isUnsure } from '../../../packages/api-client/src/pending.ts'

const lost = { status: 0, code: 'NETWORK' }
function make(saved = { list: [] }) {
  let n = 0
  return createPending({ read: () => saved.list, write: (l) => (saved.list = JSON.parse(JSON.stringify(l))), makeKey: () => `k${Math.random()}-${++n}`, now: () => 1 })
}
const recorder = (...results) => {
  const calls = []
  const send = async (body, key) => {
    calls.push({ body, key })
    const r = results.shift()
    if (r) throw r
    return 'ok'
  }
  return { calls, send }
}

test('结果不明：断网、超时、5xx 算；普通 4xx 不算；重试时登录失效、限流、幂等冲突也算', () => {
  for (const status of [0, 408, 500, 502, 504]) assert.equal(isUnsure({ status }, false), true)
  assert.equal(isUnsure(new TypeError('x'), false), true)
  for (const status of [400, 401, 403, 404, 409, 422, 429]) assert.equal(isUnsure({ status }, false), false)
  for (const status of [401, 403, 425, 429]) assert.equal(isUnsure({ status }, true), true)
  assert.equal(isUnsure({ status: 409, code: 'PLT_IDEMPOTENCY_CONFLICT' }, true), true)
  assert.equal(isUnsure({ status: 409, code: 'TXN_ORDER_NOT_PAYABLE' }, true), false)
})

test('没收到结果：重新打开页面后重试，键和内容不变；成功后相同内容用新的键', async () => {
  const saved = { list: [] }
  const { calls, send } = recorder(lost, { status: 401 })
  await assert.rejects(make(saved).submit('pay:1', { fen: 100 }, send))
  const reopened = make(saved)
  assert.deepEqual(reopened.get('pay:1').body, { fen: 100 })
  await assert.rejects(reopened.submit('pay:1', { fen: 100 }, send), /unconfirmed/)
  assert.equal(calls.length, 1)
  await assert.rejects(reopened.retry('pay:1', send))
  assert.ok(reopened.get('pay:1'), '重试时登录失效，不能当作没执行')
  assert.equal(await reopened.retry('pay:1', send), 'ok')
  assert.equal(reopened.get('pay:1'), undefined)
  await reopened.submit('pay:1', { fen: 100 }, send)
  assert.equal(new Set(calls.slice(0, 3).map((c) => c.key)).size, 1)
  assert.notEqual(calls[3].key, calls[0].key)
})

test('发送前就记下：页面在等待时被关掉，也能找回', () => {
  const saved = { list: [] }
  void make(saved).submit('pay:1', { fen: 100 }, () => new Promise(() => {}))
  assert.equal(make(saved).get('pay:1').body.fen, 100)
})

test('明确失败就清掉；不再登记后可以重新提交；不同订单互不影响', async () => {
  const s = make()
  await assert.rejects(s.submit('pay:1', 1, recorder({ status: 409 }).send))
  assert.equal(s.get('pay:1'), undefined)
  await assert.rejects(s.submit('pay:1', 1, recorder(lost).send))
  assert.equal(await s.submit('pay:2', 1, recorder().send), 'ok')
  assert.ok(s.get('pay:1'))
  s.drop('pay:1')
  assert.equal(await s.submit('pay:1', 1, recorder().send), 'ok')
})

test('确认结果的过程中提示一直在，有结果才消失', async () => {
  const s = make()
  await assert.rejects(s.submit('pay:1', 1, recorder(lost).send))
  let finish
  const again = s.retry('pay:1', () => new Promise((r) => (finish = r)))
  assert.ok(s.unsure('pay:1'))
  assert.throws(() => s.drop('pay:1'), /still sending/)
  assert.ok(s.get('pay:1'), '正在确认时不能清除')
  finish('ok')
  await again
  assert.equal(s.unsure('pay:1'), undefined)
})

test('上一次还没返回时再点，不会再发一次', async () => {
  const s = make()
  let finish
  let sent = 0
  const first = s.submit('pay:1', 1, () => (sent++, new Promise((r) => (finish = r))))
  assert.equal(s.busy('pay:1'), true)
  assert.equal(s.unsure('pay:1'), undefined)
  await assert.rejects(s.submit('pay:1', 1, async () => sent++))
  await assert.rejects(s.retry('pay:1', async () => sent++))
  finish('ok')
  await first
  assert.equal(sent, 1)
  assert.equal(s.busy('pay:1'), false)
})

test('S52：列出所有要处理的记录；第一次还在发送的不算，确认结果的过程中仍然算', async () => {
  const store = make()
  const { send } = recorder(lost, lost)
  await assert.rejects(store.submit('order:1', {}, send))
  await assert.rejects(store.submit('register:2', {}, send))
  let finish
  const waiting = store.submit('order:3', {}, () => new Promise((r) => (finish = r)))
  assert.deepEqual(store.unsureList().map((p) => p.op), ['order:1', 'register:2'])
  finish('ok')
  await waiting
  let back
  const again = store.retry('order:1', () => new Promise((r) => (back = r)))
  assert.equal(store.unsureList().length, 2)
  back('ok')
  await again
  assert.deepEqual(store.unsureList().map((p) => p.op), ['register:2'])
})
