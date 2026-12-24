/** S31 讲解页签：缺项归并、排序、人数条件（S31-AC-12） */
import assert from 'node:assert/strict'
import { test } from 'node:test'
import { gaps, moved, playersOf, ranges } from '../src/pages/rules/lessonView.ts'

const row = (players, issues, exts = []) => ({ players, exts, issues, units: 1, chars: 1, ready: !issues.length })

test('同样的问题按人数归到一起，没问题的不列', () => {
  const got = gaps([row(1, ['NO_SOLO']), row(2, ['MISSING_END']), row(3, ['MISSING_END']), row(4, []), row(2, ['MISSING_END'], ['海洋'])])
  assert.deepEqual(got, [
    { exts: [], players: '1', issues: ['NO_SOLO'] },
    { exts: [], players: '2~3', issues: ['MISSING_END'] },
    { exts: ['海洋'], players: '2', issues: ['MISSING_END'] }
  ])
  assert.equal(ranges([5, 2, 3]), '2~3、5')
})

test('上移下移，到头不动', () => {
  assert.deepEqual(moved(['a', 'b', 'c'], 'b', -1), ['b', 'a', 'c'])
  assert.deepEqual(moved(['a', 'b'], 'b', 1), ['a', 'b'])
})

test('没有人数条件时不显示', () => {
  assert.equal(playersOf({ min_players: null, max_players: null }), undefined)
  assert.deepEqual(playersOf({ min_players: 3, max_players: null }), { min: 3, max: undefined })
})
