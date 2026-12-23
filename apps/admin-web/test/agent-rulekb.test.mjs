// S24c 建库卡片的纯逻辑：默认值、必填、限制复制要确认、只交选中桌游的来源。
import assert from 'node:assert/strict'
import { test } from 'node:test'
import { chooseTitle, extOptions, initKb, OTHER_EXT, pickTitle, scannedPages, shown, toBuild } from '../src/pages/agent/rulekb.ts'

const display = (docs, o = {}) => ({
  game: '甲',
  titles: [
    { id: 't1', name: '甲', code: 'G1', editions: [{ id: 'e1', name: '标准版', language: '中文' }] },
    { id: 't2', name: '乙', code: 'G2', editions: [{ id: 'e2', name: 'a', language: '' }, { id: 'e3', name: 'b', language: '' }] }
  ],
  pick: 0, docs, max_micro: 5000000, ...o
})
const saved = (o = {}) => ({ source_id: 's1', title_id: 't1', kind: 'RULEBOOK', name: '规则书', language: '中文', pages: 8, scanned: 0, copy_limited: false, problem: null, ...o })
const file = (o = {}) => ({ file_id: 'f1', kind: 'RULEBOOK', name: '上传', pages: 4, scanned: 2, copy_limited: false, problem: null, ...o })

test('只有一个版本时自动选好，多个版本要店长选', () => {
  const d = display([saved()])
  assert.deepEqual(pickTitle(d, 't1'), { title: 't1', edition: 'e1' })
  assert.deepEqual(pickTitle(d, 't2'), { title: 't2', edition: '' })
  assert.deepEqual(toBuild(d, initKb(d)), { title_id: 't1', edition_id: 'e1', copy_ok: false, docs: [{ source_id: 's1' }] })
})

test('上传的文件要补说明；扫描页计入提示', () => {
  const d = display([file()])
  const f = initKb(d)
  assert.equal(toBuild(d, f), null)
  assert.equal(scannedPages(d, f), 2)
  Object.assign(f.rows[0], { publisher: ' 出版社 ', language: '英文', license: '官网公开' })
  assert.deepEqual(toBuild(d, f).docs, [
    { file_id: 'f1', upload: { kind: 'RULEBOOK', name: '上传', publisher: '出版社', language: '英文', version: null, license: '官网公开' } }
  ])
})

test('限制复制的要勾选确认；去掉后不再要求', () => {
  const d = display([saved(), saved({ source_id: 's2', kind: 'FAQ', copy_limited: true })])
  const f = initKb(d)
  assert.equal(toBuild(d, f), null)
  assert.equal(toBuild(d, { ...f, copyOk: true }).copy_ok, true)
  f.rows[1].keep = false
  assert.deepEqual(toBuild(d, f).docs, [{ source_id: 's1' }])
})

test('没有规则书、文件打不开、属于别的桌游的来源都不能用', () => {
  const faq = display([saved({ kind: 'FAQ' })])
  assert.equal(toBuild(faq, initKb(faq)), null)
  const bad = display([saved({ problem: 'PASSWORD' })])
  assert.equal(toBuild(bad, initKb(bad)), null)
  const other = display([saved({ title_id: 't2' })])
  assert.equal(shown(other, other.docs[0], initKb(other)), false)
  assert.equal(toBuild(other, initKb(other)), null)
})

const storm = { id: 'x1', title_id: 't9', name: '风暴海', edition: '中文版', language: '中文' }
const withExt = (docs) => {
  const d = display(docs)
  d.titles[0].expansions = [storm, { ...storm, id: 'x2', title_id: 't8', name: '冰海' }]
  return d
}

test('扩展保存过的资料一起列出，只能算那个扩展的；只有扩展规则书不能建库（S29）', () => {
  const d = withExt([saved(), saved({ source_id: 's9', title_id: 't9' })])
  const f = initKb(d)
  assert.deepEqual(toBuild(d, f).docs, [{ source_id: 's1' }, { source_id: 's9', expansion: { edition_id: 'x1' } }])
  assert.deepEqual(extOptions(d, 't1', d.docs[1]), { base: false, list: [storm] })
  assert.equal(extOptions(d, 't1', d.docs[0]).list.length, 2)
  f.rows[0].keep = false
  assert.equal(toBuild(d, f), null)
})

test('店里没登记的扩展要填名称；换桌游后扩展重新选（S29）', () => {
  const d = withExt([saved(), saved({ source_id: 's2', kind: 'FAQ' })])
  const f = initKb(d)
  f.rows[1].ext = OTHER_EXT
  assert.equal(toBuild(d, f), null)
  f.rows[1].extName = ' 沙海 '
  assert.deepEqual(toBuild(d, f).docs[1], { source_id: 's2', expansion: { name: '沙海' } })
  assert.deepEqual(chooseTitle(d, f, 't2').rows.map((r) => r.ext), ['', ''])
})
