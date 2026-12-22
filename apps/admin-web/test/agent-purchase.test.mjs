// S27e 采购入库卡片的纯逻辑：表单核对、合计、整单请求。
import assert from 'node:assert/strict'
import { test } from 'node:test'
import { initForm, problemsOf, toOrder, totals } from '../src/pages/agent/purchase.ts'

const title = (o = {}) => ({ name: '新游', base_name: null, min_players: null, max_players: null, duration_min: null, difficulty: null, ...o })
const edition = { name: '中文版', language: '中文', publisher: null }
const display = () => ({
  purchased_on: '2026-12-20',
  purchase_channel: 'ONLINE',
  stated_total_fen: null,
  lines: [
    { name: '甲', count: 2, unit_price_fen: 12850, pick: 0, choices: [{ kind: 'EDITION', edition_id: 'e1' }, { kind: 'NEW_EDITION', title_id: 't1' }], title: title(), edition, notes: [] },
    { name: '乙', count: 1, unit_price_fen: null, pick: null, choices: [{ kind: 'NEW_EDITION', title_id: 't2' }, { kind: 'NEW_TITLE' }], title: title({ aliases: ['B'], cover_url: 'https://x/c.jpg' }), edition, notes: [] }
  ]
})

test('没选归属、没填必填项时不能提交', () => {
  const d = display()
  const f = initForm(d)
  assert.deepEqual(problemsOf(d.lines[0], f.rows[0]), [])
  assert.deepEqual(problemsOf(d.lines[1], f.rows[1]), ['PICK'])
  assert.equal(toOrder(d, f), null)
  f.rows[1].pick = 1
  assert.deepEqual(problemsOf(d.lines[1], f.rows[1]), ['TITLE'])
  Object.assign(f.rows[1], { min: '4', max: '2', minutes: '60', difficulty: '2' })
  assert.deepEqual(problemsOf(d.lines[1], f.rows[1]), ['TITLE']) // 下限大于上限
  f.rows[1].min = '2'
  assert.deepEqual(problemsOf(d.lines[1], f.rows[1]), [])
})

test('数量、单价不合法会指出；空单价表示未知', () => {
  const d = display()
  const f = initForm(d)
  for (const count of ['0', '51', '1.5', '', 'a']) assert.deepEqual(problemsOf(d.lines[0], { ...f.rows[0], count }), ['COUNT'])
  for (const price of ['-1', '1.234', 'abc']) assert.deepEqual(problemsOf(d.lines[0], { ...f.rows[0], price }), ['PRICE'])
  assert.deepEqual(problemsOf(d.lines[0], { ...f.rows[0], price: '' }), [])
})

test('整单请求：三种归属、去掉的行不提交、合计按分算', () => {
  const d = display()
  const f = initForm(d)
  Object.assign(f.rows[1], { pick: 1, min: '2', max: '4', minutes: '60', difficulty: '2', base: ' 甲 ' })
  assert.deepEqual(totals(f), { boxes: 3, fen: 25700, unpriced: 1 })
  assert.deepEqual(toOrder(d, f), {
    purchased_on: '2026-12-20',
    purchase_channel: 'ONLINE',
    lines: [
      { count: 2, unit_price_fen: 12850, edition_id: 'e1' },
      {
        count: 1,
        unit_price_fen: null,
        title: { name: '新游', base_name: '甲', min_players: 2, max_players: 4, duration_min: 60, difficulty: 2, aliases: ['B'], cover_url: 'https://x/c.jpg' },
        edition
      }
    ]
  })
  f.rows[1].pick = 0
  assert.deepEqual(toOrder(d, f).lines[1], { count: 1, unit_price_fen: null, title_id: 't2', edition })
  f.rows[0].keep = false
  assert.equal(toOrder(d, f).lines.length, 1)
  f.rows[1].keep = false
  assert.equal(toOrder(d, f), null)
})
