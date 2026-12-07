// S14b：门店地图按楼层筛选、绘制顺序（纯函数）。
import assert from 'node:assert/strict'
import { test } from 'node:test'
import { currentFloor, floorElements } from '../src/services/floorMap.ts'

const el = (id, kind, floor) => ({ id, kind, floor, x: 0, y: 0, w: 1, h: 1 })

test('默认第一层；选过且还存在就用选的', () => {
  const floors = [{ code: '1F' }, { code: '2F' }]
  assert.equal(currentFloor(floors), '1F')
  assert.equal(currentFloor(floors, '2F'), '2F')
  assert.equal(currentFloor(floors, '3F'), '1F') // 楼层被删了
  assert.equal(currentFloor([]), '1F')
})

test('只取当前楼层，区域在底、文字在顶，同类保持原顺序；没写楼层的算 1F', () => {
  const els = [el('a', 'LABEL', '1F'), el('b', 'TABLE', '1F'), el('c', 'ROOM', '1F'), el('d', 'TABLE', '2F'), el('e', 'WALL'), el('f', 'TABLE', '1F')]
  assert.deepEqual(
    floorElements(els, '1F').map((e) => e.id),
    ['c', 'e', 'b', 'f', 'a']
  )
  assert.deepEqual(
    floorElements(els, '2F').map((e) => e.id),
    ['d']
  )
})

import { boxesOf, freeByFloor, parseView, HEIGHT } from '../src/services/floorMap.ts'

test('S14c-AC-03 立体盒子：按格子换像素，墙比桌高，圆桌标记，只取当前层', () => {
  const els = [
    { id: 'w', kind: 'WALL', x: 0, y: 0, w: 40, h: 1, floor: '1F' },
    { id: 't', kind: 'TABLE', ref_id: 'T1', x: 2, y: 3, w: 4, h: 4, floor: '1F', shape: 'ROUND', rotation: 45 },
    { id: 'u', kind: 'TABLE', ref_id: 'T2', x: 2, y: 3, w: 4, h: 4, floor: '2F' }
  ]
  const boxes = boxesOf(els, '1F', 10)
  assert.deepEqual(boxes.map((b) => b.id), ['w', 't'])
  const t = boxes[1]
  assert.deepEqual([t.x, t.y, t.w, t.d, t.rotation, t.round], [20, 30, 40, 40, 45, true])
  assert.ok(boxes[0].h > t.h && t.h > 0)
  assert.equal(HEIGHT.ROOM, 0)
})

test('每层空桌数；视图选择只认 3d / flat', () => {
  const els = [
    { id: 'a', kind: 'TABLE', ref_id: 'T1', floor: '1F', x: 0, y: 0, w: 1, h: 1 },
    { id: 'b', kind: 'TABLE', ref_id: 'T2', floor: '1F', x: 0, y: 0, w: 1, h: 1 },
    { id: 'c', kind: 'TABLE', ref_id: 'T3', floor: '2F', x: 0, y: 0, w: 1, h: 1 },
    { id: 'd', kind: 'WALL', floor: '3F', x: 0, y: 0, w: 1, h: 1 }
  ]
  const tables = [
    { id: 'T1', status: 'FREE' },
    { id: 'T2', status: 'BUSY' },
    { id: 'T3', status: 'FREE' }
  ]
  assert.deepEqual(freeByFloor(els, tables), { '1F': 1, '2F': 1, '3F': 0 })
  assert.equal(parseView('flat'), 'flat')
  assert.equal(parseView(undefined), '3d')
  assert.equal(parseView('x'), '3d')
})

import { roomOf } from '../src/services/floorMap.ts'

test('桌子所在区域：同层且中心在区域内', () => {
  const els = [
    { id: 'r', kind: 'ROOM', label: '包厢 A', floor: '2F', x: 0, y: 0, w: 10, h: 10 },
    { id: 'a', kind: 'TABLE', ref_id: 'T1', floor: '2F', x: 2, y: 2, w: 4, h: 4 },
    { id: 'b', kind: 'TABLE', ref_id: 'T2', floor: '1F', x: 2, y: 2, w: 4, h: 4 }
  ]
  assert.deepEqual(roomOf(els, 'T1'), { floor: '2F', room: '包厢 A' })
  assert.deepEqual(roomOf(els, 'T2'), { floor: '1F', room: undefined })
  assert.equal(roomOf(els, 'T9'), undefined)
})
