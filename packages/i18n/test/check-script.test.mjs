// S22-AC-06：新增未翻译的硬编码中文、缺译文的键，lint-i18n 失败并指出文件和行号
import assert from 'node:assert/strict'
import { spawnSync } from 'node:child_process'
import { mkdirSync, mkdtempSync, rmSync, writeFileSync } from 'node:fs'
import { tmpdir } from 'node:os'
import { join } from 'node:path'
import { test } from 'node:test'

const SCRIPT = new URL('../../../scripts/check-i18n.mjs', import.meta.url).pathname

function fixture(files) {
  const dir = mkdtempSync(join(tmpdir(), 'i18n-check-'))
  for (const [p, text] of Object.entries(files)) {
    mkdirSync(join(dir, p, '..'), { recursive: true })
    writeFileSync(join(dir, p), text)
  }
  return dir
}
const run = (dir) => spawnSync(process.execPath, [SCRIPT, `--apps=${dir}`], { encoding: 'utf8' })

const DICT = `const d = { 你好: ['Hello', 'こんにちは'], '共 {{n}} 张': ['{{n}} items', '{{n}} 枚'] }\nexport default d\n`

test('全部经过 t() 且有译文：通过', () => {
  const dir = fixture({
    'src/i18n/locales/a.ts': DICT,
    'src/Page.tsx': `const x = 1 // 注释里的中文不管\nexport const P = () => <div title={t('你好')}>{t('共 {{n}} 张', { n: x })}</div>\nexport const raw = '演示数据' // i18n-exempt 演示数据\n`
  })
  const r = run(dir)
  rmSync(dir, { recursive: true })
  assert.equal(r.status, 0, r.stdout)
})

test('硬编码中文、模板拼接、缺译文、占位不一致都会失败', () => {
  const dir = fixture({
    'src/i18n/locales/a.ts': DICT + `export const bad = 0\n`,
    'src/i18n/locales/b.ts': `export default { 坏占位: ['{{a}} x', '{{a}}'], 你好: ['Hi', 'こんにちは'] }\n`,
    'src/Page.tsx': `export const P = ({ n }) => <div>硬编码<span>{t('没有译文')}</span>{\`共 \${n} 张\`}{t('坏占位')}</div>\n`
  })
  const r = run(dir)
  rmSync(dir, { recursive: true })
  assert.equal(r.status, 1)
  assert.match(r.stdout, /Page\.tsx:1:\d+ 未翻译的中文："硬编码"/)
  assert.match(r.stdout, /未翻译的中文模板字符串/)
  assert.match(r.stdout, /键 "没有译文" 没有英文 \/ 日文译文/)
  assert.match(r.stdout, /坏占位.*占位/)
  assert.match(r.stdout, /你好.*译法不同/)
})
