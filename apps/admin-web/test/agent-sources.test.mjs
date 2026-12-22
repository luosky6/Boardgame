// S27f 找规则卡片的纯逻辑：默认值、必填核对、只提交还没保存的。
import assert from 'node:assert/strict'
import { test } from 'node:test'
import { initSources, lacksLicense, levelOf, toSources } from '../src/pages/agent/sources.ts'

const src = (o = {}) => ({
  url: 'https://a.example.com/r.pdf', site: 'a.example.com', kind: 'RULEBOOK', level: 'A', name: '规则书', publisher: '出版社',
  language: '中文', version: null, license: '可免费下载', basis: '官网', download: true, saved_for: [], ...o
})
const display = (o = {}) => ({
  game: '甲', titles: [{ id: 't1', name: '甲', code: 'G1' }, { id: 't2', name: '甲二', code: 'G2' }], pick: 0,
  sources: [src(), src({ url: 'https://a.example.com/faq', kind: 'FAQ', license: null, download: false })], ...o
})

test('授权说明没填、作品没选时不能提交', () => {
  const d = display()
  const f = initSources(d)
  assert.equal(lacksLicense(f.rows[1]), true)
  assert.equal(toSources(d, f), null)
  f.rows[1].license = ' 官网公开提供 '
  assert.equal(toSources(d, f)[1].license, '官网公开提供')
  assert.equal(toSources(d, { ...f, title: '' }), null)
  assert.equal(initSources(display({ pick: null })).title, '')
})

test('去掉的不提交，也不要求填完；全去掉时不能提交', () => {
  const d = display()
  const f = initSources(d)
  f.rows[1].keep = false
  const out = toSources(d, f)
  assert.deepEqual(out.map((x) => [x.url, x.title_id, x.version, x.download]), [['https://a.example.com/r.pdf', 't1', null, true]])
  f.rows[0].keep = false
  assert.equal(toSources(d, f), null)
})

test('再试时只提交没成功的', () => {
  const d = display()
  const f = initSources(d)
  f.rows[1].license = 'x'
  const done = { 'https://a.example.com/r.pdf': { ok: true }, 'https://a.example.com/faq': { ok: false, error: 'e' } }
  assert.deepEqual(toSources(d, f, done).map((x) => x.url), ['https://a.example.com/faq'])
})

test('官方回复是 B 级，其余是 A 级', () => {
  assert.equal(levelOf('REPLY'), 'B')
  assert.equal(levelOf('ERRATA'), 'A')
})
