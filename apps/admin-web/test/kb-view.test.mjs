// S29 规则库页面的纯逻辑：没有标题的段落怎么称呼、按页分组、五样内容怎么分、先看哪一页签。
import assert from 'node:assert/strict'
import { test } from 'node:test'
import { byPage, extraTitle, firstTab, sectionName, splitBooks, splitNotes } from '../src/pages/rules/kbView.ts'

const seg = (code, doc, page, o = {}) => ({ code, doc, page, title: '', text: '正文', covers: [], ext: null, ...o })
const note = (kind, status) => ({ code: kind + status, kind, status, text: '', basis: '', source_level: 'A', sections: [], supersedes: [] })

test('段落没有标题时用正文开头，太长截断', () => {
  assert.equal(sectionName({ title: '准备', text: 'x' }), '准备')
  assert.equal(sectionName({ title: '', text: '每人 2 枚\n金币' }), '每人 2 枚 金币')
  assert.equal(sectionName({ title: '', text: '一'.repeat(30) }), `${'一'.repeat(24)}…`)
})

test('正文开头就是标题时不重复显示', () => {
  assert.equal(extraTitle({ title: '准备', text: '准备\n每人 2 枚' }), '')
  assert.equal(extraTitle({ title: '准备', text: '每人 2 枚' }), '准备')
  assert.equal(extraTitle({ title: '', text: '每人 2 枚' }), '')
})

test('同一页归到一起，不同资料、不同扩展分开', () => {
  const pages = byPage([seg('R1-1', 'a', 1), seg('R1-2', 'a', 1), seg('R2-1', 'a', 2), seg('RB2-1', 'b', 2, { ext: 'E1' })])
  assert.deepEqual(pages.map((p) => [p.key, p.rows.length, p.ext]), [['R1-1', 2, null], ['R2-1', 1, null], ['RB2-1', 1, 'E1']])
})

test('规则书和术语表是正文，勘误和问答另外核对', () => {
  const sources = [{ doc: 'a', kind: 'RULEBOOK' }, { doc: 'g', kind: 'GLOSSARY' }, { doc: 'f', kind: 'FAQ' }]
  const r = splitBooks({ sources, sections: [seg('1', 'a', 1), seg('2', 'f', 1), seg('3', 'g', 1), seg('4', '没有', 1)] })
  assert.deepEqual([r.book.map((s) => s.code), r.official.map((s) => s.code)], [['1', '3', '4'], ['2']])
})

test('先看没处理的内容，都处理完才看测试题；旧格式和已发布的不变', () => {
  const kb = (o = {}) => ({ format: 'WHOLE', status: 'DRAFT', patches: [], figures: [], ...o })
  const pit = note('PITFALL', 'PENDING')
  const unclear = note('UNCLEAR', 'PENDING')
  assert.equal(firstTab(kb({ patches: [pit, unclear], figures: [{ status: null }] })), 'figures')
  assert.equal(firstTab(kb({ patches: [unclear, pit], figures: [{ status: 'ADDED' }] })), 'pitfalls')
  assert.equal(firstTab(kb({ patches: [note('PITFALL', 'AUTO'), unclear] })), 'notes')
  assert.equal(firstTab(kb({ patches: [note('HOUSE', 'STAFF')] })), 'tests')
  assert.equal(firstTab(kb({ format: 'CHUNK', patches: [pit] })), 'tests')
  assert.equal(firstTab(kb({ status: 'PUBLISHED', patches: [pit] })), 'tests')
  const n = splitNotes({ patches: [pit, unclear, note('HOUSE', 'STAFF')] })
  assert.deepEqual([n.pitfalls.length, n.pitfallsWaiting, n.notes.length, n.notesWaiting], [1, 1, 2, 1])
})
