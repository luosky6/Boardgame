import assert from 'node:assert/strict'
import test from 'node:test'
import { boardStats, parseBoardView, pickedText, staffMapLayout, tableTone } from '../src/services/staffMap.ts'

const els = [
  { id: 'r', kind: 'ROOM', x: 1, y: 1, w: 10, h: 8, floor: '2F', label: '包厢' },
  { id: 'a', kind: 'TABLE', ref_id: 'T1', x: 2, y: 2, w: 5, h: 5, floor: '1F' },
  { id: 'b', kind: 'TABLE', ref_id: 'T2', x: 10, y: 2, w: 3, h: 3, floor: '1F', shape: 'ROUND' },
  { id: 'c', kind: 'TABLE', ref_id: 'T3', x: 3, y: 3, w: 4, h: 4, floor: '2F' },
  { id: 's', kind: 'SHELF', x: 20, y: 0, w: 1, h: 10, floor: '1F', label: '桌游墙' },
  { id: 'x', kind: 'TABLE', ref_id: 'GONE', x: 0, y: 0, w: 2, h: 2, floor: '1F' }
]
const opts = { cell: 10, minW: 60, minH: 50, pad: 0, maxScale: 4 }

test('S14d-AC-01 / S14h-AC-06 只画当前楼层；横纵分别整体放大到最小桌够尺寸，裁到外接范围', () => {
  const m = staffMapLayout(els, '1F', ['T1', 'T2', 'T3', 'T4'], opts)
  assert.deepEqual(m.tables.map((t) => t.ref_id), ['T1', 'T2'])
  assert.deepEqual(m.fixtures.map((f) => f.id), ['s'])
  const a = m.tables[0]
  const b = m.tables[1]
  // 最窄的桌 3 格 → 横向每格 60/3 = 20；最矮 3 格 → 纵向每格 50/3
  assert.equal(b.w, 60)
  assert.equal(b.h, 50)
  assert.equal(a.w, 100)
  assert.equal(a.h, Math.round((5 * 50) / 3))
  assert.equal(b.round, true)
  // 相对位置按比例：T1 左边 2×20，T2 左边 10×20；裁到外接范围后 T1 在 0
  assert.equal(a.x, 0)
  assert.equal(b.x - a.x, 200 - 40)
  // 最右是货架 (20 + 1) × 20
  assert.equal(m.width, 420 - 40)
  // 没摆在任何楼层的桌
  assert.deepEqual(m.unplaced, ['T4'])
})

test('S14h-AC-03 演示门店：桌子挨得近也不重叠，且都不小于最小尺寸', () => {
  const demo = [
    [3, 3, 5, 3], [10, 3, 5, 3], [17, 3, 5, 3], [3, 9, 5, 3], [10, 9, 5, 3], [17, 9, 5, 3], [3, 15, 8, 4], [13, 15, 8, 4]
  ].map(([x, y, w, h], i) => ({ id: `t${i}`, kind: 'TABLE', ref_id: `T${i}`, x, y, w, h, floor: '1F' }))
  const m = staffMapLayout(demo, '1F', demo.map((e) => e.ref_id))
  assert.equal(m.tables.length, 8)
  for (const t of m.tables) assert.ok(t.w >= 200 && t.h >= 184, `${t.ref_id} ${t.w}×${t.h}`)
  const hit = (p, q) => p.x < q.x + q.w && q.x < p.x + p.w && p.y < q.y + q.h && q.y < p.y + p.h
  for (const p of m.tables) for (const q of m.tables) if (p !== q) assert.ok(!hit(p, q), `${p.ref_id} 压到 ${q.ref_id}`)
})

test('S14h 放大有上限：特别小的桌按中心单独放大', () => {
  const m = staffMapLayout([{ id: 'a', kind: 'TABLE', ref_id: 'T1', x: 0, y: 0, w: 1, h: 1, floor: '1F' }], '1F', ['T1'], opts)
  // 每格最多 40，1 格的桌还不够 60×50 → 单独放大到最小尺寸
  assert.equal(m.tables[0].w, 60)
  assert.equal(m.tables[0].h, 50)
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
