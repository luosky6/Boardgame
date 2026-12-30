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

// S50-AC-02：日期是顾客选的上海自然日，凌晨的时段可能仍属前一营业日。
import { reservationRanges, canStart, reservationSlots } from '../src/services/reserveTime.ts'

const store = {
  business_day_cutoff: '06:00:00',
  business_hours: {
    mon: { open: '12:00:00', close: '02:00:00' },
    tue: null,
    wed: { open: '10:15:00', close: '19:20:00' }
  }
}
const monday = '2026-12-07'
const ranges = (day, minutes, now = NOW, limit = 14) => reservationRanges(store, day, minutes, now, limit)

test('S50-AC-02 跨午夜可以恰好打烊结束，时长变长后原开始时间失效', () => {
  const short = ranges(monday, 150)
  const long = ranges(monday, 180)
  assert.equal(canStart(short, '23:30'), true)
  assert.equal(canStart(long, '23:30'), false)
  assert.equal(canStart(long, '23:01'), false)
  assert.equal(canStart(long, '23:00'), true)
  assert.equal(canStart(long, '11:59'), false)
  assert.equal(reservationSlots(long).at(-1), '23:00')
  assert.equal(reservationSlots(short).at(-1), '23:30')
})

test('S50-AC-02 凌晨沿用前一天的营业时间，休息日没有白天时段', () => {
  assert.deepEqual(ranges('2026-12-08', 60), [{ start: '00:00', end: '01:00' }])
  assert.deepEqual(ranges('2026-12-08', 180), [])
  assert.deepEqual(ranges('2026-12-08', 60, Date.parse('2026-12-07T17:00:00Z')), [])
  assert.deepEqual(ranges('2026-12-10', 60), [])
})

test('S50-AC-02 精确到分钟的开门、打烊和自定义切日，手选时间不越界', () => {
  const wed = ranges('2026-12-09', 60)
  assert.deepEqual(wed, [{ start: '10:15', end: '18:20' }])
  assert.equal(canStart(wed, '18:21'), false)
  assert.equal(canStart(wed, '18:20'), true)
  assert.equal(canStart(wed, '10:80'), false)
  const early = { ...store, business_day_cutoff: '00:45:00' }
  assert.deepEqual(reservationRanges(early, '2026-12-08', 60, NOW, 14), [{ start: '00:00', end: '00:44' }])
})

test('S50-AC-02 当前时刻不能选，最远按实际提前时长截断，不能凑整半小时仍能预约', () => {
  const now = Date.parse('2026-12-07T14:58:00Z')
  assert.deepEqual(reservationSlots(ranges(monday, 180, now)), ['23:00'])
  assert.deepEqual(reservationSlots(ranges(monday, 181, now)), ['22:59'])
  assert.deepEqual(ranges(monday, 181, now, 0), [])
  assert.deepEqual(ranges('2026-12-09', 60, Date.parse('2026-12-08T03:27:00Z'), 1), [{ start: '10:15', end: '11:27' }])
})
