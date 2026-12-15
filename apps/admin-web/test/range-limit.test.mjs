// S23-AC-06：后台日期范围按规则配置的最长天数限制。
import assert from 'node:assert/strict'
import { test } from 'node:test'
import { clampRange, spanDays } from '../src/rangeLimit.ts'

test('区间天数含首尾', () => {
  assert.equal(spanDays('2026-12-01', '2026-12-01'), 1)
  assert.equal(spanDays('2026-12-01', '2026-12-14'), 14)
  assert.equal(spanDays('2026-02-27', '2026-03-02'), 4)
})

test('不超上限原样返回；超过则把结束日收回到开始日 + 上限 - 1', () => {
  assert.deepEqual(clampRange(['2026-12-01', '2026-12-14'], 14), { range: ['2026-12-01', '2026-12-14'], clamped: false })
  assert.deepEqual(clampRange(['2026-12-01', '2026-12-31'], 14), { range: ['2026-12-01', '2026-12-14'], clamped: true })
  assert.deepEqual(clampRange(['2026-12-01', '2027-01-05'], 30), { range: ['2026-12-01', '2026-12-30'], clamped: true })
})

test('没读到上限时不限制（交给后端校验）', () => {
  assert.deepEqual(clampRange(['2026-01-01', '2026-12-31'], undefined), { range: ['2026-01-01', '2026-12-31'], clamped: false })
})
