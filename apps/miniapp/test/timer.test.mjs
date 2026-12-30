// S4-T06/T07：计时显示、时间换算、颜色深浅、拖动命中（纯函数）。
import assert from 'node:assert/strict'
import { test } from 'node:test'
import { clockOffset, clockText, elapsed, hitTest, seatMark, shadeLevels, timeToIso } from '../src/services/timer.ts'

const START = '2026-12-05T10:00:00Z' // 上海 18:00

test('已计时长按小时:分钟显示，可带秒', () => {
  const now = Date.parse('2026-12-05T11:05:09Z')
  assert.equal(elapsed(START, now), '1:05')
  assert.equal(elapsed(START, now, true), '1:05:09')
  assert.equal(elapsed(START, Date.parse(START) - 5000), '0:00') // 时钟偏差不出现负数
})

test('用服务端时间校正手机时钟', () => {
  const local = Date.parse('2026-12-05T10:00:00Z')
  const offset = clockOffset('2026-12-05T10:02:00Z', local)
  assert.equal(offset, 120000)
  assert.equal(elapsed(START, local + offset), '0:02')
})

test('上海时间显示与选择', () => {
  assert.equal(clockText(START), '18:00')
  const now = Date.parse('2026-12-05T17:10:00Z') // 上海 01:10（次日）
  assert.equal(timeToIso('00:30', now), '2026-12-05T16:30:00.000Z')
  assert.equal(timeToIso('23:30', now), '2026-12-05T15:30:00.000Z') // 昨天 23:30
})

test('颜色深浅：越早越深', () => {
  assert.deepEqual(shadeLevels([START, '2026-12-05T10:30:00Z', '2026-12-05T11:00:00Z']), [3, 1, 0])
  assert.deepEqual(shadeLevels([START, START]), [3, 3])
})

test('拖动松手命中桌卡', () => {
  const rects = [
    { id: 'a', left: 0, top: 0, width: 100, height: 80 },
    { id: 'b', left: 110, top: 0, width: 100, height: 80 }
  ]
  assert.equal(hitTest(rects, 150, 40), 'b')
  assert.equal(hitTest(rects, 105, 40), undefined)
  assert.equal(seatMark('x', true), 'x:1')
})

test('桌况点选与换桌确认文案', async () => {
  const { moveText, toggle } = await import('../src/services/board.ts')
  const a = { id: '1', tableId: 't1', name: 'T1-01' }
  const b = { id: '2', tableId: 't2', name: '小明' }
  let sel = toggle([], a)
  sel = toggle(sel, b)
  assert.equal(sel.length, 2)
  assert.equal(toggle(sel, a).length, 1)
  const target = { code: 'T002', free: false, activeCount: 3, capacity: 4 }
  assert.equal(moveText(sel, 't2', target), '把 T1-01 移到 T002；计时不中断')
  assert.equal(moveText([b], 't2', target), undefined)
  assert.equal(
    moveText(sel, 't3', { code: 'T003', free: true, activeCount: 0, capacity: 1 }),
    '把 T1-01、小明 移到 T003；该桌空闲，将自动锁桌；移入后 2 人，超过建议人数 1；计时不中断'
  )
})

test('换桌确认提示原桌释放', async () => {
  const { moveText } = await import('../src/services/board.ts')
  const a = { id: '1', tableId: 't1', name: 'T1-01' }
  const t = { code: 'T002', free: false, activeCount: 1, capacity: 4 }
  assert.equal(moveText([a], 't2', t, ['T001']), '把 T1-01 移到 T002；T001 将释放；计时不中断')
})

test('提交时间：当天只写时分，隔天带日期（按上海时间，S37）', async () => {
  const { sinceText } = await import('../src/services/timer.ts')
  const at = Date.parse('2026-12-29T15:50:00Z') // 上海 23:50
  assert.equal(sinceText(at, at + 5 * 60_000), '23:50')
  assert.equal(sinceText(at, at + 20 * 60_000), '12-29 23:50')
})

test('S50-AC-03 新访客、新绑定可标新，解除绑定不算新登记', async () => {
  const { freshSeat } = await import('../src/services/timer.ts')
  assert.equal(freshSeat('a', false, []), true)
  assert.equal(freshSeat('a', true, [seatMark('a', false)]), true)
  assert.equal(freshSeat('a', false, [seatMark('a', true)]), false)
  assert.equal(freshSeat('a', true, [seatMark('a', true)]), false)
  assert.equal(freshSeat('b', false, [seatMark('a', false)]), true)
})
