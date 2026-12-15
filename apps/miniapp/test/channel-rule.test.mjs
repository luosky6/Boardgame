// S23-AC-07：渠道码本机保留天数来自后端配置，读不到用 7。
import assert from 'node:assert/strict'
import { test } from 'node:test'
import { DEFAULT_KEEP_DAYS, isFresh, normalizeKeepDays } from '../src/services/channelRule.ts'

const DAY = 24 * 3600 * 1000

test('保留天数：合法正整数原样用，其他回到默认 7', () => {
  assert.equal(DEFAULT_KEEP_DAYS, 7)
  assert.equal(normalizeKeepDays(3), 3)
  assert.equal(normalizeKeepDays(30), 30)
  for (const bad of [undefined, null, 0, -1, 1.5, '7', NaN]) assert.equal(normalizeKeepDays(bad), 7)
})

test('超过保留天数就不再上报（改为 3 天）', () => {
  const now = Date.now()
  assert.equal(isFresh(now - 2 * DAY, now, 3), true)
  assert.equal(isFresh(now - 3 * DAY, now, 3), true)
  assert.equal(isFresh(now - 3 * DAY - 1, now, 3), false)
  assert.equal(isFresh(now - 5 * DAY, now, 7), true)
})
