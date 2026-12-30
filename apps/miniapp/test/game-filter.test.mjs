// S54 桌游分类和筛选（S54-AC-05）
import assert from 'node:assert/strict'
import { test } from 'node:test'
import { categoryOptions, matches, mechanicOptions, sheetCount } from '../src/services/gameFilter.ts'

const term = (id, kind, active = true) => ({ id, name: id, kind, active, sort: 0 })
const terms = [term('聚会', 'CATEGORY'), term('德式', 'CATEGORY'), term('战棋', 'CATEGORY'), term('停用', 'CATEGORY', false), term('记忆', 'MECHANIC'), term('推理', 'MECHANIC'), term('合作', 'MECHANIC'), term('旧机制', 'MECHANIC', false)]
const game = (id, category_ids, mechanics, o = {}) => ({ id, category_ids, mechanics, min_players: 2, max_players: 6, skip_players: [], difficulty: 1, duration_min: 30, ...o })
const items = [
  game('甲', ['聚会', '停用'], ['记忆', '推理', '旧机制']),
  game('乙', ['聚会', '德式'], ['推理'], { max_players: 4 }),
  game('丙', ['德式'], ['合作'], { difficulty: 5, duration_min: 120, skip_players: [3] })
]
const ids = (f) => items.filter((x) => matches(x, f)).map((x) => x.id)

test('大类、机制、人数、难度、时长', () => {
  assert.deepEqual(ids({}), ['甲', '乙', '丙'])
  assert.deepEqual(ids({ category: '聚会' }), ['甲', '乙'])
  assert.deepEqual(ids({ category: '聚会', mechanic: '记忆' }), ['甲'])
  assert.deepEqual(ids({ players: 6 }), ['甲', '丙'])
  assert.deepEqual(ids({ players: 3 }), ['甲', '乙'])
  assert.deepEqual(ids({ difficulty: 1 }), ['甲', '乙'])
  assert.deepEqual(ids({ difficulty: 4 }), ['丙'])
  assert.deepEqual(ids({ maxDuration: 60 }), ['甲', '乙'])
})

test('没有桌游和停用的不显示；机制按款数排，款数跟着人数变、顺序不变', () => {
  assert.deepEqual(categoryOptions(items, terms, {}).map((x) => x.id), ['聚会', '德式'])
  const count = (f) => mechanicOptions(items, terms, f).map((x) => [x.name, x.count])
  assert.deepEqual(count({}), [['推理', 2], ['记忆', 1], ['合作', 1]])
  assert.deepEqual(count({ category: '聚会' }), [['推理', 2], ['记忆', 1]])
  assert.deepEqual(count({ category: '聚会', mechanic: '记忆', players: 6 }), [['推理', 1], ['记忆', 1]])
  assert.equal(sheetCount({ category: '聚会', mechanic: '记忆', players: 4 }), 1)
  // 选了再搜索，结果里没有这一类：选中的还在，能取消
  assert.deepEqual(categoryOptions([items[2]], terms, { category: '聚会' }).map((x) => x.id), ['聚会', '德式'])
  assert.deepEqual(mechanicOptions([items[2]], terms, { category: '聚会', mechanic: '记忆' }), [{ name: '记忆', count: 0 }])
})
