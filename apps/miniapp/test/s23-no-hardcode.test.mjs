// S23-AC-10：扫描前端源码，spec §1 的 8 项不再写死数字；上海时区偏移只剩一处定义。
import assert from 'node:assert/strict'
import { readdirSync, readFileSync, statSync } from 'node:fs'
import { dirname, join, relative } from 'node:path'
import { test } from 'node:test'
import { fileURLToPath } from 'node:url'

const ROOT = join(dirname(fileURLToPath(import.meta.url)), '../../..')
const walk = (dir, out = []) => {
  for (const n of readdirSync(dir)) {
    const p = join(dir, n)
    if (statSync(p).isDirectory()) {
      if (n !== 'node_modules') walk(p, out)
    } else if (/\.(ts|tsx)$/.test(n) && !/\.d\.ts$/.test(n)) out.push(p)
  }
  return out
}
// 译文词典不算（文案里的数字只在它的中文键里，且已改成 {{参数}}）
const src = (app) => walk(join(ROOT, app, 'src')).filter((f) => !f.includes('/locales/'))
const files = [...src('apps/miniapp'), ...src('apps/admin-web'), ...walk(join(ROOT, 'packages/i18n/src'))]
const read = (f) => readFileSync(f, 'utf8')
const hits = (re) =>
  files
    .flatMap((f) =>
      read(f)
        .split('\n')
        .map((line, i) => ({ f: relative(ROOT, f), i: i + 1, line }))
        .filter((x) => re.test(x.line) && !/^\s*(\/\/|\*|\/\*)/.test(x.line))
    )
    .map((x) => `${x.f}:${x.i} ${x.line.trim()}`)

const rules = [
  ['密码最少字符数', /至少 8 个字符|min(imum)?Length\s*[=:]\s*8\b/],
  ['想玩桌游上限', /最多选 5 个|最多 5 个|wish\.length\s*>=\s*5\b/],
  ['登记可删除分钟', /10 分钟内可删除|DELETE_WINDOW/],
  ['积分即将过期窗口', /30 天内(过期|没有)|expiring_30d/],
  ['购物车数量上限', /MAX_QTY/],
  ['导出 / 质量 / 预测 31 天', /最长 31 天|value=\{31\}/],
  ['营业报表 / 总览 62 天', /最长 62 天/],
  ['外部因素报表 366 天', /最长 366 天/],
  ['工作记录 31 天', /MAX_DAYS\s*=\s*31|最长 31 天，来自/],
  ['渠道保留 7 天', /KEEP_MS|7 天内有效/]
]
for (const [name, re] of rules) {
  test(`S23-AC-10 不再写死：${name}`, () => {
    assert.deepEqual(hits(re), [])
  })
}

test('S23-AC-10 上海时区偏移只在 packages/i18n 定义一处', () => {
  const found = hits(/8\s*\*\s*3600(\s*\*\s*1000|e3|_000)/)
  assert.equal(found.length, 1, found.join('\n'))
  assert.match(found[0], /^packages\/i18n\/src\/index\.ts/)
})

// S28d §2、§3、§5：改为后台设置的各项，后端和前端都不再有写死的常量
const py = (dir) =>
  readdirSync(dir).flatMap((n) => {
    const p = join(dir, n)
    if (statSync(p).isDirectory()) return py(p)
    return n.endsWith('.py') ? [p] : []
  })

test('S28d 参数不再写死', () => {
  assert.deepEqual(hits(/MAX_POLLS|不少于 3 人|PRICE_IN\b/), [])
  const old = /\b(MAX_ITEMS|REMIND_GAP|DAILY_LIMIT|RATING_MIN_COUNT|PROMPT_WINDOW|POPULAR_WISH_WEIGHT|UNMET_WEIGHT|BOT_TICKETS|MODE_MAP)\b|get_settings\(\)\.pay_timeout/
  const found = py(join(ROOT, 'backend/app')).filter((f) => old.test(read(f)))
  assert.deepEqual(found, [])
})
