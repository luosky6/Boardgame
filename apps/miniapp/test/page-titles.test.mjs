// S22：运行时改写导航栏标题用的路由 → 标题表，必须与各页 index.config.ts 的静态标题一致（漏登记会显示中文）
import assert from 'node:assert/strict'
import { readdirSync, readFileSync, existsSync } from 'node:fs'
import { test } from 'node:test'
import { PAGE_TITLES } from '../src/i18n/pageTitles.ts'

const SRC = new URL('../src/', import.meta.url)

test('pageTitles 与每页 index.config.ts 的标题一致', () => {
  const found = {}
  for (const pkg of readdirSync(SRC)) {
    const dir = new URL(`${pkg}/`, SRC)
    if (!existsSync(dir) || pkg === 'i18n') continue
    let pages = []
    try {
      pages = readdirSync(dir)
    } catch {
      continue
    }
    for (const page of pages) {
      const cfg = new URL(`${page}/index.config.ts`, dir)
      if (!existsSync(cfg)) continue
      const m = /navigationBarTitleText:\s*'([^']*)'/.exec(readFileSync(cfg, 'utf8'))
      if (m) found[`/${pkg}/${page}/index`] = m[1]
    }
  }
  assert.ok(Object.keys(found).length > 40)
  assert.deepEqual({ ...PAGE_TITLES }, found)
})
