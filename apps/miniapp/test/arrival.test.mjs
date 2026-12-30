// S16：桌游库首页文字（预计发货到月 / 到日、到店、展示依据）。
import assert from 'node:assert/strict'
import { test } from 'node:test'
import { arrivedLines, metricText, ratingText, shipText, showcaseHeading } from '../src/services/arrival.ts'

test('预计发货：到日、到月、未填、在路上、已到店', () => {
  const day = { arrival_status: 'CROWDFUNDING', ship_on: '2027-03-15', ship_precision: 'DAY' }
  assert.equal(shipText(day), '预计 2027 年 3 月 15 日发货')
  assert.equal(shipText(day, true), '预计 2027/3/15 发货')
  const month = { arrival_status: 'CROWDFUNDING', ship_on: '2027-06-01', ship_precision: 'MONTH' }
  assert.equal(shipText(month), '预计 2027 年 6 月发货')
  assert.equal(shipText(month, true), '预计 2027/6 发货')
  assert.equal(shipText({ arrival_status: 'CROWDFUNDING', ship_on: null, ship_precision: null }), '众筹中，发货时间待定')
  assert.equal(shipText({ arrival_status: 'IN_TRANSIT' }), '已发货，快到了')
  assert.equal(shipText({ arrival_status: 'ARRIVED' }), '')
})

test('到店行', () => {
  assert.deepEqual(arrivedLines({ arrived_on: '2026-12-05', available_count: 2 }), ['12/05 到店', '2 盒可用'])
  assert.deepEqual(arrivedLines({ arrived_on: null, available_count: 0 }), ['暂无可用'])
})

test('首页展示标题与依据', () => {
  assert.deepEqual(showcaseHeading('PLAYS', 30), { title: '热门桌游', sub: '近 30 天游玩次数最多' })
  assert.equal(showcaseHeading('MANUAL', 30).title, '店长推荐')
  const item = { plays: 42, wishers: 12, title: { rating_avg: 4.56 } }
  assert.equal(metricText(item, 'PLAYS', 30), '近 30 天玩了 42 次')
  assert.equal(metricText(item, 'POPULAR', 7), '12 人想玩')
  assert.equal(metricText({ ...item, wishers: 0 }, 'POPULAR', 7), '近 7 天玩了 42 次')
  assert.equal(metricText(item, 'RATING', 30), '评分 4.6')
  assert.equal(metricText({ ...item, pinned: true }, 'PLAYS', 30), '店长推荐')
})

test('评分文字：人数不足不显示平均分', () => {
  assert.equal(ratingText({ count: 0 }), '还没有评分')
  assert.equal(ratingText({ avg: null, count: 2 }), '评分人数不足（2 人）')
  assert.equal(ratingText({ avg: 4, count: 3 }), '4.0 分 · 3 人评分')
})

test('预计发货：中文月日不补零（其它语言补零在词典加载后由页面验证）', () => {
  const day = { arrival_status: 'CROWDFUNDING', ship_on: '2027-03-05', ship_precision: 'DAY' }
  assert.equal(shipText(day, true), '预计 2027/3/5 发货')
  assert.equal(shipText(day), '预计 2027 年 3 月 5 日发货')
})
