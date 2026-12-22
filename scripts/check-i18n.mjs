#!/usr/bin/env node
/**
 * lint-i18n（S22 spec §5，ADR 0012）：
 *  1. 两端 src/ 里不在 t() / tl() / N_() 中的中文字面量、模板字符串、JSX 文本（行尾或上一行有 i18n-exempt 注释的除外）；
 *  2. 代码里用到的键，英文或日文译文缺失 / 为空；
 *  3. 译文的插值占位与中文键不一致；
 *  4. 同一个键在不同词典文件里译法不同；
 *  5. 数据字典的类型名称（后端 plt/dict_defaults.py）缺少译文。
 *
 * 用法：node scripts/check-i18n.mjs [路径前缀 ...] [--apps=目录,目录]   （给了前缀只报这些路径下的源码问题，词典检查照做）
 *      node scripts/check-i18n.mjs --stats           （按文件统计未翻译的中文处数）
 */
import { readdirSync, readFileSync, statSync } from 'node:fs'
import { createRequire } from 'node:module'
import { dirname, join, relative, resolve } from 'node:path'
import { fileURLToPath, pathToFileURL } from 'node:url'

const ROOT = resolve(dirname(fileURLToPath(import.meta.url)), '..')
const require = createRequire(join(ROOT, 'apps/admin-web/package.json'))
const ts = require('typescript')

const CJK = /[぀-ヿ㐀-䶿一-鿿豈-﫿！-｠　-〿]/
const HAN = /[㐀-䶿一-鿿]/
const T_FUNCS = new Set(['t', 'N_'])
const args = process.argv.slice(2)
// --apps=a,b 换成别的目录（脚本自身的测试用），默认扫两端
const appsArg = args.find((a) => a.startsWith('--apps='))
const APPS = appsArg ? appsArg.slice(7).split(',').map((a) => resolve(ROOT, a)) : ['apps/admin-web', 'apps/miniapp'].map((a) => join(ROOT, a))
const STATS = args.includes('--stats')
const prefixes = args.filter((a) => !a.startsWith('--')).map((p) => relative(ROOT, resolve(p)))

const errors = []
const report = (file, pos, msg) => errors.push({ file, pos, msg })

function walk(dir, out = []) {
  for (const name of readdirSync(dir)) {
    const p = join(dir, name)
    const st = statSync(p)
    if (st.isDirectory()) {
      if (name === 'node_modules' || name === 'locales') continue
      walk(p, out)
    } else if (/\.(ts|tsx)$/.test(name) && !/\.d\.ts$/.test(name) && !/\.config\.ts$/.test(name)) {
      out.push(p)
    }
  }
  return out
}

/** 调用里第一个参数是中文键的函数：t('…')、N_('…')、x.t('…')、tl(lang, '…') */
function keyArgIndex(call) {
  const c = call.expression
  if (ts.isIdentifier(c)) {
    if (T_FUNCS.has(c.text)) return 0
    if (c.text === 'tl') return 1
  }
  if (ts.isPropertyAccessExpression(c) && c.name.text === 't') return 0
  return -1
}

function ctxOf(call, idx) {
  const opt = call.arguments[idx + 1]
  if (!opt || !ts.isObjectLiteralExpression(opt)) return null
  for (const p of opt.properties) {
    if (ts.isPropertyAssignment(p) && p.name.getText() === 'ctx' && ts.isStringLiteralLike(p.initializer)) return p.initializer.text
  }
  return null
}

function isConsoleArg(node) {
  for (let n = node.parent; n; n = n.parent) {
    if (ts.isCallExpression(n)) {
      const c = n.expression
      return ts.isPropertyAccessExpression(c) && ts.isIdentifier(c.expression) && c.expression.text === 'console'
    }
    if (ts.isBlock(n) || ts.isSourceFile(n)) return false
  }
  return false
}

const usedKeys = new Map() // key -> first "file:line"

function scanFile(abs, app) {
  const text = readFileSync(abs, 'utf8')
  const rel = relative(ROOT, abs)
  const lines = text.split('\n')
  if (lines.slice(0, 5).some((l) => l.includes('i18n-exempt-file'))) return 0
  const sf = ts.createSourceFile(abs, text, ts.ScriptTarget.Latest, true, abs.endsWith('.tsx') ? ts.ScriptKind.TSX : ts.ScriptKind.TS)
  const exempt = (node) => {
    const line = sf.getLineAndCharacterOfPosition(node.getStart(sf)).line
    const endLine = sf.getLineAndCharacterOfPosition(node.getEnd()).line
    return [line - 1, line, endLine].some((l) => l >= 0 && lines[l]?.includes('i18n-exempt'))
  }
  const where = (node) => {
    const { line, character } = sf.getLineAndCharacterOfPosition(node.getStart(sf))
    return `${line + 1}:${character + 1}`
  }
  let count = 0
  const flag = (node, msg) => {
    if (exempt(node)) return
    count++
    report(rel, where(node), msg)
  }

  const visit = (node) => {
    if (ts.isCallExpression(node)) {
      const idx = keyArgIndex(node)
      if (idx >= 0) {
        const a = node.arguments[idx]
        if (a && ts.isStringLiteralLike(a)) {
          const ctx = ctxOf(node, idx)
          const key = ctx ? `${a.text}|${ctx}` : a.text
          if (!usedKeys.has(`${app}\u0000${key}`)) usedKeys.set(`${app}\u0000${key}`, `${rel}:${where(a)}`)
          node.arguments.forEach((x, i) => i !== idx && visit(x))
          ts.forEachChild(node.expression, visit)
          return
        }
        if (a && ts.isTemplateExpression(a) && CJK.test(a.getText(sf))) {
          flag(a, `t() 里不能用模板字符串拼中文，改成 t('… {{x}} …', { x })`)
        }
      }
    }
    visitLeaf(node)
    ts.forEachChild(node, visit)
  }
  const visitLeaf = (node) => {
    if (ts.isStringLiteralLike(node) || ts.isJsxText(node)) {
      if (!HAN.test(node.text)) return
      if (ts.isImportDeclaration(node.parent) || ts.isExportDeclaration(node.parent)) return
      if (isConsoleArg(node)) return
      flag(node, `未翻译的中文：${JSON.stringify(node.text.trim().slice(0, 40))}`)
    } else if (ts.isTemplateExpression(node)) {
      const parts = [node.head.text, ...node.templateSpans.map((s) => s.literal.text)]
      if (parts.some((p) => HAN.test(p)) && !isConsoleArg(node)) flag(node, `未翻译的中文模板字符串：${JSON.stringify(node.getText(sf).slice(0, 50))}`)
    } else if (node.kind === ts.SyntaxKind.RegularExpressionLiteral) {
      if (HAN.test(node.getText(sf))) flag(node, '正则里有中文：确属解析用途请加 i18n-exempt 注释说明')
    }
  }
  visit(sf)
  return count
}

// ---------- 源码 ----------
const stats = []
for (const app of APPS) {
  for (const f of walk(join(app, 'src'))) {
    const n = scanFile(f, app)
    if (n) stats.push([relative(ROOT, f), n])
  }
}

// ---------- 词典 ----------
async function loadDict(file) {
  const mod = await import(pathToFileURL(file).href)
  return mod.default ?? {}
}
function localeFiles(app) {
  const dir = join(app, 'src/i18n/locales')
  try {
    return readdirSync(dir).filter((n) => n.endsWith('.ts')).map((n) => join(dir, n))
  } catch {
    return []
  }
}
const SHARED = [join(ROOT, 'packages/i18n/src/terms.ts')]
const placeholders = (s) => [...String(s).matchAll(/\{\{\s*(\w+)\s*\}\}/g)].map((m) => m[1]).sort().join(',')
const forms = (v) => (typeof v === 'string' ? [v] : v && typeof v === 'object' ? [v.one, v.other] : [v])

const dictErrors = []
const merged = {} // app -> Map(key -> {en, ja, file})
const sharedMap = new Map()
async function mergeInto(map, file) {
  const d = await loadDict(file)
  const rel = relative(ROOT, file)
  for (const [k, v] of Object.entries(d)) {
    const [en, ja] = v ?? []
    const prev = map.get(k)
    if (prev && JSON.stringify([prev.en, prev.ja]) !== JSON.stringify([en, ja])) {
      dictErrors.push(`${rel}: 键 ${JSON.stringify(k)} 与 ${prev.file} 译法不同（${JSON.stringify([prev.en, prev.ja])} ≠ ${JSON.stringify([en, ja])}），统一成一种，或用 ctx 区分语境`)
      continue
    }
    if (!prev) map.set(k, { en, ja, file: rel })
    const base = k.split('|')[0]
    const want = placeholders(base)
    for (const [lang, val] of [['en', en], ['ja', ja]]) {
      for (const s of forms(val)) {
        if (typeof s !== 'string' || !s.trim()) dictErrors.push(`${rel}: 键 ${JSON.stringify(k)} 缺 ${lang} 译文`)
        else if (placeholders(s) !== want) dictErrors.push(`${rel}: 键 ${JSON.stringify(k)} 的 ${lang} 译文占位 {{${placeholders(s)}}} 与中文 {{${want}}} 不一致`)
        else if (lang === 'en' && HAN.test(s)) dictErrors.push(`${rel}: 键 ${JSON.stringify(k)} 的英文译文里有汉字`)
      }
    }
  }
}
for (const f of SHARED) await mergeInto(sharedMap, f)
for (const app of APPS) {
  const map = new Map(sharedMap)
  for (const f of localeFiles(app)) await mergeInto(map, f)
  merged[app] = map
}

// 代码用到的键都要有译文
const missing = []
for (const [compound, at] of usedKeys) {
  const [app, key] = compound.split('\u0000')
  if (!merged[app].has(key)) missing.push(`${at}: 键 ${JSON.stringify(key)} 没有英文 / 日文译文`)
}

// 数据字典的类型名称（后端默认值文件里的中文）；值的名称自带三语，由后端测试检查
const DICT_DEFAULTS = 'backend/app/plt/dict_defaults.py'
const adminDict = merged[join(ROOT, 'apps/admin-web')]
if (adminDict) {
  for (const m of readFileSync(join(ROOT, DICT_DEFAULTS), 'utf8').matchAll(/_T\(\s*"([a-z_.]+)",\s*"([^"]+)"/g)) {
    if (!adminDict.has(m[2])) missing.push(`${DICT_DEFAULTS} ${m[1]}: ${JSON.stringify(m[2])} 没有译文（加到 apps/admin-web/src/i18n/locales/dicts.ts）`)
  }
}

// ---------- 输出 ----------
const inScope = (file) => !prefixes.length || prefixes.some((p) => file.startsWith(p))
if (STATS) {
  stats.sort((a, b) => b[1] - a[1])
  for (const [f, n] of stats) if (inScope(f)) console.log(String(n).padStart(5), f)
  console.log(`合计 ${stats.filter(([f]) => inScope(f)).reduce((s, [, n]) => s + n, 0)} 处未翻译`)
  process.exit(0)
}
const shown = errors.filter((e) => inScope(e.file))
for (const e of shown) console.log(`${e.file}:${e.pos} ${e.msg}`)
const shownMissing = missing.filter((m) => !prefixes.length || prefixes.some((p) => m.startsWith(p)) || m.startsWith(DICT_DEFAULTS))
for (const m of shownMissing) console.log(m)
for (const m of dictErrors) console.log(m)
const total = shown.length + shownMissing.length + dictErrors.length
if (total) {
  console.log(`\nlint-i18n：${shown.length} 处未翻译的中文，${shownMissing.length} 个键缺译文，${dictErrors.length} 个词典问题（S22 spec §5；确属业务数据请在该行加 // i18n-exempt 原因）`)
  process.exit(1)
}
console.log('lint-i18n：通过')
