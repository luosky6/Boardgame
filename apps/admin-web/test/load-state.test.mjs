// S47-AC-01、02：0、没权限、没读出来、旧数据、正在读要分得开
import assert from 'node:assert/strict'
import { test } from 'node:test'
import { isLoadFailure, loadState, sumKnown } from '../src/loadState.ts'

const err = (status) => Object.assign(new Error('x'), { status })

test('读取的五种情况', () => {
  assert.equal(loadState({ data: undefined, error: null }), 'loading')
  assert.equal(loadState({ data: [], error: null }), 'ok')
  assert.equal(loadState({ data: [], error: err(500) }), 'stale')
  assert.equal(loadState({ data: undefined, error: new TypeError('Failed to fetch') }), 'failed')
  assert.equal(loadState({ data: undefined, error: err(403) }), 'denied')
  assert.equal(loadState({ data: [1], error: err(403) }), 'denied') // 权限被收回后不再显示旧数字
})

test('合计：有一部分没读出来就没有合计，不能当 0', () => {
  assert.equal(sumKnown([{ state: 'ok', n: 0 }, { state: 'ok', n: 0 }]), 0)
  assert.equal(sumKnown([{ state: 'ok', n: 1 }, { state: 'failed', n: 0 }]), undefined)
  assert.equal(sumKnown([{ state: 'ok', n: 1 }, { state: 'loading', n: 0 }]), undefined)
  assert.equal(sumKnown([{ state: 'stale', n: 2 }, { state: 'denied', n: 0 }]), 2)
  assert.equal(sumKnown([{ state: 'denied', n: 0 }, { state: 'denied', n: 0 }]), undefined)
})

test('没权限、不存在、登录过期不提醒；断网和服务端错误要提醒', () => {
  for (const s of [401, 403, 404]) assert.equal(isLoadFailure(err(s)), false)
  assert.equal(isLoadFailure(err(500)), true)
  assert.equal(isLoadFailure(err(429)), true)
  assert.equal(isLoadFailure(new TypeError('Failed to fetch')), true)
  assert.equal(isLoadFailure(null), false)
})
