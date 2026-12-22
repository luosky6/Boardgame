import assert from 'node:assert/strict'
import { test } from 'node:test'
import { hasTable, spellTable } from '../src/pages/rules/tableText.ts'

test('竖线表格改成每格带表头，表格外的文字不变', () => {
  const text = '查阅表\n环球 | 帝国 | 股价\n2 | - | 200\n6-10 | 5 | 600\n满 11 块就安全。'
  assert.ok(hasTable(text))
  const out = spellTable(text)
  assert.equal(out, '查阅表\n环球：2；股价：200\n环球：6-10；帝国：5；股价：600\n满 11 块就安全。')
  assert.ok(!hasTable(out))
})

test('多出来的格子不丢，没有表格时不变', () => {
  assert.equal(spellTable('a | b\n1 | 2 | 3'), 'a：1；b：2；3')
  assert.ok(!hasTable('只有一行 | 不算表格'))
  assert.equal(spellTable('普通文字\n第二行'), '普通文字\n第二行')
})
