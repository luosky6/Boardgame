// S7a-T04：预约日期时间换算（纯函数）。
import assert from 'node:assert/strict'
import { test } from 'node:test'
import { dayOf, isoToLocal, localToIso, minutesText, slotText } from '../src/services/reserveTime.ts'

const NOW = Date.parse('2026-12-05T17:30:00Z') // 上海 12-06 01:30

test('上海日期跨过 UTC 日界', () => {
  assert.equal(dayOf(NOW), '2026-12-06')
  assert.equal(dayOf(NOW, 1), '2026-12-07')
})

test('本地日期时间与 ISO 互转', () => {
  const iso = localToIso('2026-12-05', '19:00')
  assert.equal(iso, '2026-12-05T11:00:00.000Z')
  assert.deepEqual(isoToLocal(iso), { day: '2026-12-05', time: '19:00' })
})

test('时段与时长显示', () => {
  assert.equal(slotText('2026-12-05T11:00:00Z', '2026-12-05T17:00:00Z'), '12-05 19:00~01:00')
  assert.equal(minutesText(180), '3 小时')
  assert.equal(minutesText(90), '1.5 小时')
  assert.equal(minutesText(45), '45 分钟')
})

import { dayChip, slotsOf } from '../src/services/reserveTime.ts'

test('日期条与时段格（S14c）', () => {
  assert.deepEqual(dayChip('2026-12-09', 2), { top: '周三', bottom: '12/09' })
  assert.deepEqual(dayChip('2026-12-07', 0), { top: '今天', bottom: '12/07' })
  const now = Date.parse('2026-12-07T11:10:00Z') // 上海 19:10
  const slots = slotsOf('2026-12-07', now, '18:00', '20:00')
  assert.deepEqual(slots.map((s) => s.time), ['18:00', '18:30', '19:00', '19:30', '20:00'])
  assert.deepEqual(slots.map((s) => s.past), [true, true, true, false, false])
})
