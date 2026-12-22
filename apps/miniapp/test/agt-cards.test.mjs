// S27b：门店助手卡片 —— 打开页面的地址、调原接口用的幂等键和请求编号。
import assert from 'node:assert/strict'
import { test } from 'node:test'
import { GAME_PAGE, RESERVE_PAGE, pageOf, viaOf } from '../src/services/agtCardRule.ts'
import { ROUTES } from '../src/routes.ts'

test('页面路径与 routes 一致', () => {
  assert.equal(GAME_PAGE, ROUTES.customer.C03Game)
  assert.equal(RESERVE_PAGE, ROUTES.customer.ReserveNew)
})

test('打开页面类卡片：预约页预填、桌游详情；执行类卡片不是页面', () => {
  assert.equal(
    pageOf({ action: 'OPEN_RESERVE', params: { date: '2026-12-23', time: '19:00', size: 4 } }),
    '/customer/ReserveNew/index?date=2026-12-23&time=19%3A00&size=4'
  )
  assert.equal(pageOf({ action: 'OPEN_RESERVE', params: { date: null, time: null, size: null } }), '/customer/ReserveNew/index')
  assert.equal(pageOf({ action: 'OPEN_GAME', params: { title_id: 'abc' } }), '/customer/C03Game/index?id=abc')
  assert.equal(pageOf({ action: 'CALL_STAFF', params: { type: 'CALL' } }), null)
})

test('幂等键就是卡片编号，请求编号带卡片编号', () => {
  assert.deepEqual(viaOf('c1'), { idempotencyKey: 'c1', requestId: 'agtcard-c1' })
})
