import assert from 'node:assert/strict'
import test from 'node:test'
import { boardStats, mapOptions, parseBoardView, pickedText, staffMapLayout, tableTone } from '../src/services/staffMap.ts'

const els = [
  { id: 'r', kind: 'ROOM', x: 1, y: 1, w: 10, h: 8, floor: '2F', label: '包厢' },
  { id: 'a', kind: 'TABLE', ref_id: 'T1', x: 2, y: 2, w: 5, h: 5, floor: '1F' },
  { id: 'b', kind: 'TABLE', ref_id: 'T2', x: 10, y: 2, w: 3, h: 3, floor: '1F', shape: 'ROUND' },
  { id: 'c', kind: 'TABLE', ref_id: 'T3', x: 3, y: 3, w: 4, h: 4, floor: '2F' },
  { id: 's', kind: 'SHELF', x: 20, y: 0, w: 1, h: 10, floor: '1F', label: '桌游墙' },
  { id: 'x', kind: 'TABLE', ref_id: 'GONE', x: 0, y: 0, w: 2, h: 2, floor: '1F' }
]
const opts = { cell: 10, minW: 60, minH: 50, pad: 0, fitW: Infinity, freeMin: 3 }

test('S14d-AC-01 / S14h-AC-06 只画当前楼层；有桌的区段放大到够最小尺寸，空白按原比例；裁到外接范围', () => {
  const m = staffMapLayout(els, '1F', ['T1', 'T2', 'T3', 'T4'], opts)
  assert.deepEqual(m.tables.map((t) => t.ref_id), ['T1', 'T2'])
  assert.deepEqual(m.fixtures.map((f) => f.id), ['s'])
  const [a, b] = m.tables
  // 横向：T1 [2,7] 50→60，空 [7,10] 30，T2 [10,13] 30→60，空 [13,20] 70，货架 [20,21] 10
  assert.deepEqual([a.x, a.w, b.x, b.w, m.width], [0, 60, 90, 60, 230])
  // 纵向：货架 [0,2] 20，T1、T2 共用 [2,5] 30→50（T2 要够 50），T1 的 [5,7] 20，货架 [7,10] 30
  assert.deepEqual([a.y, a.h, b.y, b.h, m.height], [20, 70, 20, 50, 120])
  assert.equal(b.round, true)
  // 没摆在任何楼层的桌
  assert.deepEqual(m.unplaced, ['T4'])
})

const hit = (p, q) => p.x < q.x + q.w && q.x < p.x + p.w && p.y < q.y + q.h && q.y < p.y + p.h

test('S14h-AC-03 演示门店：桌子挨得近也不重叠，且都不小于最小尺寸', () => {
  const demo = [
    [3, 3, 5, 3], [10, 3, 5, 3], [17, 3, 5, 3], [3, 9, 5, 3], [10, 9, 5, 3], [17, 9, 5, 3], [3, 15, 8, 4], [13, 15, 8, 4]
  ].map(([x, y, w, h], i) => ({ id: `t${i}`, kind: 'TABLE', ref_id: `T${i}`, x, y, w, h, floor: '1F' }))
  const m = staffMapLayout(demo, '1F', demo.map((e) => e.ref_id))
  assert.equal(m.tables.length, 8)
  for (const t of m.tables) assert.ok(t.w >= 200 && t.h >= 228, `${t.ref_id} ${t.w}×${t.h}`)
  for (const p of m.tables) for (const q of m.tables) if (p !== q) assert.ok(!hit(p, q), `${p.ref_id} 压到 ${q.ref_id}`)
})

test('S14h-AC-15 两层演示地图的一楼：小圆桌不会把整张图撑大，6 张桌一屏放下（宽不超过 686），不重叠', () => {
  const wall = (id, x, y, w, h) => ({ id, kind: 'WALL', x, y, w, h, floor: '1F' })
  const one = [
    wall('n', 0, 0, 40, 1), wall('s', 0, 23, 40, 1), wall('w', 0, 1, 1, 22), wall('e', 39, 1, 1, 22),
    ...[0, 1, 2, 3].map((i) => ({ id: `t${i}`, kind: 'TABLE', ref_id: `T${i + 1}`, x: 3 + 8 * (i % 2), y: 3 + 7 * Math.floor(i / 2), w: 5, h: 5, floor: '1F' })),
    ...[0, 1].map((i) => ({ id: `r${i}`, kind: 'TABLE', ref_id: `T${i + 5}`, x: 19, y: 4 + 7 * i, w: 3, h: 3, floor: '1F', shape: 'ROUND' })),
    ...[0, 1, 2, 3].map((r) => ({ id: `s${r}`, kind: 'SHELF', x: 27 + 5 * (r % 2), y: 3 + 7 * Math.floor(r / 2), w: 2, h: 6, floor: '1F' })),
    { id: 'd', kind: 'DESK', x: 26, y: 19, w: 7, h: 2, floor: '1F' }
  ]
  const m = staffMapLayout(one, '1F', ['T1', 'T2', 'T3', 'T4', 'T5', 'T6'])
  assert.equal(m.tables.length, 6)
  assert.ok(m.width <= 686, `宽 ${m.width}`)
  for (const t of m.tables) assert.ok(t.w >= 200 && t.h >= 228, `${t.ref_id} ${t.w}×${t.h}`)
  for (const p of m.tables) for (const q of m.tables) if (p !== q) assert.ok(!hit(p, q), `${p.ref_id} 压到 ${q.ref_id}`)
  // 货架、前台仍在桌子右边，墙仍包住全图
  const shelf = m.fixtures.find((f) => f.id === 's0')
  assert.ok(shelf.x >= Math.max(...m.tables.map((t) => t.x + t.w)))
})

test('S14d-AC-01 空楼层和未知桌', () => {
  const m = staffMapLayout(els, '3F', ['T1'], opts)
  assert.equal(m.tables.length, 0)
  assert.equal(m.width, 0)
  // 桌况里已经没有的桌（GONE）不画
  assert.ok(!staffMapLayout(els, '1F', ['T1'], opts).tables.some((t) => t.ref_id === 'GONE'))
})

const t = (over = {}) => ({ service_status: 'IN_SERVICE', session_id: null, over_capacity: false, held: null, seats: [], ...over })

test('S14d-AC-04 统计与状态色', () => {
  const tables = [
    t(),
    t({ session_id: 's', seats: [{ status: 'ACTIVE' }, { status: 'ACTIVE' }] }),
    t({ service_status: 'MAINTENANCE' }),
    t({ session_id: 's2', over_capacity: true, seats: [{ status: 'ACTIVE' }] }),
    t({ held: { start_at: 'x' } })
  ]
  assert.deepEqual(boardStats(tables), { people: 3, free: 2, total: 5 })
  assert.deepEqual(tables.map(tableTone), ['free', 'busy', 'off', 'alert', 'held'])
  assert.equal(tableTone(t({ session_id: 's', seats: [{ status: 'QUOTED' }] })), 'alert')
})

test('S14d-AC-03 浮条文字与视图选择', () => {
  const code = (id) => ({ a: 'T2', b: 'T5' })[id]
  assert.equal(pickedText([{ tableId: 'a' }, { tableId: 'b' }], code), '已选 2 位 · 跨 T2、T5')
  assert.equal(pickedText([{ tableId: 'a' }], code), '已选 1 位 · T2')
  assert.equal(parseBoardView('list'), 'list')
  assert.equal(parseBoardView(undefined), 'map')
})

test('S50-AC-03 入桌登记按实际桌况展示，追加人数计入容量提示，不阻止超员', async () => {
  const { registrationInfo } = await import('../src/services/staffMap.ts')
  const table = t({ capacity: 4 })
  const can = () => true
  assert.deepEqual(registrationInfo(table, 4, can), { status: 'FREE', existing: 0, over: false, allowed: true })
  assert.equal(registrationInfo({ ...table, held: {} }, 1, can).status, 'HELD')
  const addOnly = (permission) => permission === 'ses.seat.add'
  assert.equal(registrationInfo(table, 1, addOnly).allowed, false)
  const busy = { ...table, session_id: 's', seats: [{ status: 'ACTIVE' }, { status: 'QUOTED' }] }
  assert.deepEqual(registrationInfo(busy, 3, addOnly), { status: 'BUSY', existing: 2, over: true, allowed: true })
  assert.equal(registrationInfo(busy, 1, () => false).allowed, false)
  assert.equal(registrationInfo({ ...table, service_status: 'MAINTENANCE' }, 1, can).allowed, false)
})

test('S50-AC-03 绑定人数只统计账号关联，保留未绑定访客', async () => {
  const { bindingText } = await import('../src/services/staffMap.ts')
  assert.equal(bindingText([true, false, false]), '3 人（已绑定 1，未绑定 2）')
  assert.equal(bindingText([false]), '1 人（已绑定 0，未绑定 1）')
})

test('S50-AC-08 横屏扩大桌卡，点击区域仍在原楼层且互不重叠', () => {
  const ids = ['T1', 'T2']
  const narrow = staffMapLayout(els, '1F', ids, mapOptions(686))
  const wide = staffMapLayout(els, '1F', ids, mapOptions(1400))
  assert.ok(wide.width > narrow.width && wide.width <= 1400)
  assert.ok(wide.tables.every((box, i) => box.w > narrow.tables[i].w))
  assert.ok(!hit(...wide.tables))
})
