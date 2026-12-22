// S28c-AC-12：两端源码里不得再有字典类型的第二份名称或颜色映射。
// 判断：同一个对象（或一组 [键, 值] 数组）里有两个以上的键属于同一个字典类型，而且值是该键的默认名称，或者是颜色 / 标签样式名。
import assert from 'node:assert/strict'
import { readdirSync, readFileSync, statSync } from 'node:fs'
import { createRequire } from 'node:module'
import { join, relative } from 'node:path'
import { test } from 'node:test'
import { DEFAULTS } from '../src/defaults.gen.ts'

const ROOT = new URL('../../..', import.meta.url).pathname
const ts = createRequire(join(ROOT, 'apps/admin-web/package.json'))('typescript')

const TYPES = Object.entries(DEFAULTS).map(([code, items]) => [code, new Map(items.map(([value, label]) => [value, label]))])
const TONE = /^(tag--\w+|gray|green|orange|red|blue|violet|brand|default|primary|success|warning|danger|ok|warn|bad)$/

function* files(dir) {
  for (const name of readdirSync(dir)) {
    const p = join(dir, name)
    if (statSync(p).isDirectory()) {
      if (name !== 'locales') yield* files(p)
    } else if (/\.tsx?$/.test(name) && !name.endsWith('.d.ts')) yield p
  }
}

/** 值里出现的字符串：'x'、N_('x')、['x', …]、{ label: 'x', … } */
function strings(node, out = []) {
  if (ts.isStringLiteralLike(node)) out.push(node.text)
  else if (ts.isCallExpression(node)) node.arguments.forEach((a) => strings(a, out))
  else if (ts.isArrayLiteralExpression(node)) node.elements.forEach((e) => strings(e, out))
  else if (ts.isObjectLiteralExpression(node)) node.properties.forEach((p) => ts.isPropertyAssignment(p) && strings(p.initializer, out))
  return out
}

export function scan(text, name = 'x.tsx') {
  const sf = ts.createSourceFile(name, text, ts.ScriptTarget.Latest, true, ts.ScriptKind.TSX)
  const hits = []
  const check = (node, pairs) => {
    for (const [code, items] of TYPES) {
      const n = pairs.filter(([k, vals]) => items.has(k) && vals.some((v) => v === items.get(k) || TONE.test(v))).length
      if (n >= 2) {
        hits.push(`${name}:${sf.getLineAndCharacterOfPosition(node.getStart(sf)).line + 1} 与字典 ${code} 重复`)
        return
      }
    }
  }
  const visit = (node) => {
    if (ts.isObjectLiteralExpression(node)) {
      check(node, node.properties.filter(ts.isPropertyAssignment).map((p) => [p.name.text ?? p.name.getText(sf), strings(p.initializer)]))
    } else if (ts.isArrayLiteralExpression(node)) {
      const rows = node.elements.map((e) => strings(e))
      if (rows.every((r) => r.length >= 2)) check(node, rows.map(([k, ...rest]) => [k, rest]))
    }
    ts.forEachChild(node, visit)
  }
  visit(sf)
  return hits
}

test('扫描能认出常见写法', () => {
  assert.equal(scan(`const A = { PAID: N_('已付清'), VOIDED: N_('已作废') }`).length, 1)
  assert.equal(scan(`const A = { PENDING: 'tag--warning', CONFIRMED: 'tag--success' }`).length, 1)
  assert.equal(scan(`const A = { OPEN: ['x', 'brand'], DONE: ['y', 'green'] }`).length, 1)
  assert.equal(scan(`const A = [['WORKDAY', N_('工作日')], ['HOLIDAY', N_('周末节假日')]]`).length, 1)
  assert.equal(scan(`const A = { FREE: N_('到店后由店员开台'), BUSY: N_('这张桌正在使用') }`).length, 0)
})

test('两端源码没有第二份名称或颜色映射', () => {
  const hits = ['apps/admin-web/src', 'apps/miniapp/src'].flatMap((d) => [...files(join(ROOT, d))].flatMap((f) => scan(readFileSync(f, 'utf8'), relative(ROOT, f))))
  assert.deepEqual(hits, [])
})
