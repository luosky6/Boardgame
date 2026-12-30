// S54 桌游分类和筛选（S54-AC-05）
import assert from 'node:assert/strict'
import { test } from 'node:test'
import { categoryOptions, matches, mechanicOptions, sheetCount, subOptions } from '../src/services/gameFilter.ts'

const term = (id, kind, parent_id = null, active = true) => ({ id, name: id, kind, parent_id, active, sort: 0 })
const terms = [term('聚会', 'CATEGORY'), term('记忆', 'SUBCATEGORY', '聚会'), term('猜词', 'SUBCATEGORY', '聚会'), term('空的', 'SUBCATEGORY', '聚会'), term('德式', 'CATEGORY'), term('战棋', 'CATEGORY'), term('停用', 'CATEGORY', null, false), term('合作', 'MECHANIC')]
const game = (id, category_ids, o = {}) => ({ id, category_ids, min_players: 2, max_players: 6, skip_players: [], difficulty: 1, duration_min: 30, mechanics: [], ...o })
const items = [
  game('甲', ['聚会', '记忆', '停用']),
  game('乙', ['聚会', '猜词', '德式'], { max_players: 4, mechanics: ['合作'] }),
  game('丙', ['德式'], { difficulty: 5, duration_min: 120, skip_players: [3], mechanics: ['合作', '推理'] })
]
const none = { mechanics: [] }
const ids = (f) => items.filter((x) => matches(x, { ...none, ...f })).map((x) => x.id)

test('大类、细分、人数、难度、时长、机制', () => {
  assert.deepEqual(ids({}), ['甲', '乙', '丙'])
  assert.deepEqual(ids({ category: '聚会' }), ['甲', '乙'])
  assert.deepEqual(ids({ category: '聚会', sub: '猜词' }), ['乙'])
  assert.deepEqual(ids({ players: 6 }), ['甲', '丙'])
  assert.deepEqual(ids({ players: 3 }), ['甲', '乙'])
  assert.deepEqual(ids({ difficulty: 1 }), ['甲', '乙'])
  assert.deepEqual(ids({ difficulty: 4 }), ['丙'])
  assert.deepEqual(ids({ maxDuration: 60 }), ['甲', '乙'])
  assert.deepEqual(ids({ mechanics: ['合作', '推理'] }), ['丙'])
})

test('没有桌游和停用的分类不显示；款数跟着其他条件变', () => {
  assert.deepEqual(categoryOptions(items, terms, none).map((x) => x.id), ['聚会', '德式'])
  assert.deepEqual(subOptions(items, terms, none), [])
  const count = (f) => subOptions(items, terms, { ...none, category: '聚会', ...f }).map((x) => [x.id, x.count])
  assert.deepEqual(count({}), [['记忆', 1], ['猜词', 1]])
  assert.deepEqual(count({ sub: '记忆' }), [['记忆', 1], ['猜词', 1]])
  assert.deepEqual(count({ players: 6 }), [['记忆', 1], ['猜词', 0]])
  // 选了大类再搜索，结果里没有这一类：选中的大类和细分还在，能取消
  const other = [items[2]]
  assert.deepEqual(categoryOptions(other, terms, { ...none, category: '聚会' }).map((x) => [x.id, x.count]), [['聚会', 0], ['德式', 1]])
  assert.deepEqual(subOptions(other, terms, { ...none, category: '聚会', sub: '记忆' }).map((x) => [x.id, x.count]), [['记忆', 0]])
  assert.deepEqual(mechanicOptions(items), ['合作', '推理'])
  assert.equal(sheetCount({ category: '聚会', players: 4, mechanics: ['合作'] }), 2)
})
