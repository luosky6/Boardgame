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
