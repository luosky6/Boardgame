import assert from 'node:assert/strict'
import test, { beforeEach } from 'node:test'
import { setLang } from '@boardgame/i18n'
import * as L from '../src/index.ts'

const item = (value, label, o = {}) => ({ value, label, label_en: null, label_ja: null, color: null, active: true, ...o })
const data = (code, ...items) => ({ types: [{ code, items }] })

beforeEach(() => {
  setLang('zh')
  L.setDicts({ types: [] })
})

test('没有接口数据时用内置默认值，按语言显示', () => {
  assert.equal(L.dictLabel('txn.order_status', 'OUTSTANDING'), '欠款')
  assert.equal(L.dictColor('txn.order_status', 'OUTSTANDING'), 'red')
  setLang('en')
  assert.equal(L.dictLabel('ops.ticket_type', 'CALL'), 'Call staff')
  setLang('ja')
  assert.equal(L.dictLabel('ops.ticket_type', 'CALL'), 'スタッフ呼び出し')
})

test('S28c-AC-07：外文为空时显示中文', () => {
  L.setDicts(data('ops.ticket_type', item('CALL', '叫店员', { label_en: '', label_ja: 'スタッフ' })))
  assert.equal(L.dictLabel('ops.ticket_type', 'CALL', 'en'), '叫店员')
  assert.equal(L.dictLabel('ops.ticket_type', 'CALL', 'ja'), 'スタッフ')
})

test('字典里没有的值显示键值本身，空值为空串；不认识的颜色按灰色', () => {
  assert.equal(L.dictLabel('txn.order_status', 'NEW_STATE'), 'NEW_STATE')
  assert.equal(L.dictLabel('txn.order_status', null), '')
  assert.equal(L.dictLabel('txn.order_status', 'constructor'), 'constructor')
  assert.equal(L.dictColor('txn.order_status', 'NEW_STATE'), 'gray')
  assert.equal(L.dictColor('ops.ticket_type', 'CALL'), 'gray')
  L.setDicts(data('txn.order_status', item('PAID', '已付清', { color: 'pink' })))
  assert.equal(L.dictColor('txn.order_status', 'PAID'), 'gray')
  // 接口里没有的值（前端比后端新）退回内置默认值
  assert.equal(L.dictLabel('txn.order_status', 'VOIDED'), '已作废')
})

test('选项：按字典顺序，不含停用的；旧记录的停用值保留', () => {
  L.setDicts(data('gam.purchase_channel', item('EXPO', '展会'), item('GIFT', '赠送', { active: false }), item('STORE', '实体店')))
  assert.deepEqual(L.dictOptions('gam.purchase_channel'), [
    { value: 'EXPO', label: '展会' },
    { value: 'STORE', label: '实体店' }
  ])
  assert.deepEqual(L.dictOptions('gam.purchase_channel', 'GIFT').map((x) => x.value), ['EXPO', 'GIFT', 'STORE'])
  assert.equal(L.dictLabel('gam.purchase_channel', 'GIFT'), '赠送')
})

test('S28c-AC-08：接口失败时用缓存；没有缓存用内置默认值；坏缓存不报错', async () => {
  const fail = () => Promise.reject(new Error('网络'))
  await L.configureDicts({ fetch: fail, read: () => data('ops.ticket_type', item('CALL', '缓存名')), write: () => assert.fail('失败时不能写缓存') })
  assert.equal(L.dictLabel('ops.ticket_type', 'CALL'), '缓存名')
  for (const bad of [null, 'x', { types: 1 }, { types: [null, { code: 'ops.ticket_type', items: [null, {}, item('CALL', '')] }] }]) {
    L.setDicts({ types: [] })
    await L.configureDicts({ fetch: fail, read: () => bad, write: () => {} })
    assert.equal(L.dictLabel('ops.ticket_type', 'CALL'), '呼叫店员')
  }
  L.setDicts({ types: [] })
  const boom = () => {
    throw new Error('存储不可用')
  }
  await L.configureDicts({ fetch: fail, read: boom, write: boom })
  assert.equal(L.dictLabel('ops.ticket_type', 'CALL'), '呼叫店员')
})

test('取到新内容：写缓存并通知订阅者；内容不对时保留原来的', async () => {
  let saved
  let calls = 0
  let next = data('ops.ticket_type', item('CALL', '新名'))
  const off = L.subscribeDicts(() => calls++)
  const before = L.dictVersion()
  await L.configureDicts({ fetch: async () => next, read: () => null, write: (d) => (saved = d) })
  assert.equal(L.dictLabel('ops.ticket_type', 'CALL'), '新名')
  assert.equal(saved, next)
  assert.equal(calls, 1)
  assert.notEqual(L.dictVersion(), before)
  next = { oops: 1 }
  await L.refreshDicts()
  assert.equal(L.dictLabel('ops.ticket_type', 'CALL'), '新名')
  assert.equal(calls, 1)
  off()
})
