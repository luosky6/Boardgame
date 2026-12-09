// S20-AC-01、S20-AC-02（切换在浏览器验证）、S20-AC-03 的纯函数部分：模式选择、营业日折算、桌况格子。
import assert from 'node:assert/strict'
import { test } from 'node:test'
import { pickMode } from '../src/services/modeRule.ts'
import { shanghaiDay, shanghaiTime, tableCell } from '../src/services/managerRule.ts'

const manager = { role_code: 'manager' }
const clerk = { role_code: 'clerk' }

test('S20-AC-01 店长记住店长模式；非店长即使本机记着也回店员模式', () => {
  assert.equal(pickMode('manager', manager), 'manager')
  assert.equal(pickMode('manager', clerk), 'staff')
  assert.equal(pickMode(undefined, manager), 'staff')
  assert.equal(pickMode('customer', manager), 'customer')
  assert.equal(pickMode('manager', null), 'customer')
})

test('S20-AC-03 服务端时间按上海时区折算营业日和时分', () => {
  assert.equal(shanghaiDay('2026-12-09T15:59:00Z'), '2026-12-09')
  assert.equal(shanghaiDay('2026-12-09T16:00:00Z'), '2026-12-10')
  assert.equal(shanghaiTime('2026-12-09T07:42:00Z'), '15:42')
})

test('S20-AC-03 桌况格子按状态给样式和文字', () => {
  assert.deepEqual(tableCell('BUSY', 4), { tone: 'busy', note: '4 人' })
  assert.deepEqual(tableCell('CHECKOUT', 2), { tone: 'checkout', note: '待结账' })
  assert.deepEqual(tableCell('MAINTENANCE', 0), { tone: 'off', note: '停用' })
  assert.deepEqual(tableCell('FREE', 0), { tone: 'free', note: '空闲' })
})
