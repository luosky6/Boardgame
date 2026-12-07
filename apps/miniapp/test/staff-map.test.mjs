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
const opts = { cell: 10, minW: 60, minH: 50, pad: 0 }

test('S14d-AC-01 只画当前楼层，桌子放大保持中心，裁到外接范围', () => {
  const m = staffMapLayout(els, '1F', ['T1', 'T2', 'T3', 'T4'], opts)
  assert.deepEqual(m.tables.map((t) => t.ref_id), ['T1', 'T2'])
  assert.deepEqual(m.fixtures.map((f) => f.id), ['s'])
  const a = m.tables[0]
  const b = m.tables[1]
  // T1 50×50 → 60×50，中心不变；T2 圆桌 30×30 → 60×50
  assert.equal(a.w, 60)
  assert.equal(a.h, 50)
  assert.equal(b.round, true)
  assert.equal(b.x - a.x, 100 - 15 - (20 - 5))
  // 外接范围：最左是 T1 的 15，最右是货架 210
  assert.equal(a.x, 0)
  assert.equal(m.width, 210 - 15)
  // 没摆在任何楼层的桌
  assert.deepEqual(m.unplaced, ['T4'])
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
