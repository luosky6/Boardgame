// S41-AC-01：营业日按上海时间和门店切日时刻换算，和后端 str/domain.py 一致。
import assert from 'node:assert/strict'
import { test } from 'node:test'
import { businessYmd, msToNextBusinessDay } from '../src/index.ts'

const sh = (text) => Date.parse(`${text}+08:00`)

test('S41-AC-01 切日 06:00：23:59、00:00、05:59 是前一天，06:00 起是新的一天', () => {
  assert.equal(businessYmd(sh('2026-12-29T23:59:00'), '06:00:00'), '2026-12-29')
  assert.equal(businessYmd(sh('2026-12-30T00:00:00'), '06:00:00'), '2026-12-29')
  assert.equal(businessYmd(sh('2026-12-30T05:59:59'), '06:00:00'), '2026-12-29')
  assert.equal(businessYmd(sh('2026-12-30T06:00:00'), '06:00:00'), '2026-12-30')
})

test('S41-AC-01 自定义切日时刻、跨年', () => {
  assert.equal(businessYmd(sh('2026-12-30T00:00:00'), '00:00:00'), '2026-12-30')
  assert.equal(businessYmd(sh('2027-01-01T04:29:59'), '04:30'), '2026-12-31')
  assert.equal(businessYmd(sh('2027-01-01T04:30:00'), '04:30'), '2027-01-01')
})

test('距离下一次切日的时间', () => {
  assert.equal(msToNextBusinessDay(sh('2026-12-30T05:59:59'), '06:00:00'), 1000)
  assert.equal(msToNextBusinessDay(sh('2026-12-30T06:00:00'), '06:00:00'), 24 * 3600 * 1000)
  assert.equal(msToNextBusinessDay(sh('2026-12-30T01:00:00'), '06:00:00'), 5 * 3600 * 1000)
})
