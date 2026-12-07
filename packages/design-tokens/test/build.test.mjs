import assert from 'node:assert/strict'
import { test } from 'node:test'
import { build, flatten, loadTokens, render } from '../src/build.mjs'

test('S14a-AC-01 所有映射都引用存在的令牌，并生成四份文件', () => {
  const files = build({ write: false })
  assert.deepEqual(Object.keys(files).sort(), ['app.css', 'miniapp.css', 'nutui.css', 'tdesign.css'])
  assert.match(files['nutui.css'], /--nutui-color-primary: var\(--color-brand, #3F51D8\);/)
  assert.match(files['tdesign.css'], /--td-brand-color: var\(--color-brand/)
  assert.match(files['app.css'], /--color-table-available:/)
  // 方向 B 新增的令牌（S14a）
  for (const k of ['color-brand-dark', 'color-table-reserved', 'color-table-alert', 'color-sidebar', 'radius-xl', 'shadow-float']) {
    assert.match(files['app.css'], new RegExp(`--${k}:`))
  }
  assert.match(files['tdesign.css'], /--td-brand-color-hover: var\(--color-brand-dark/)
})

test('引用不存在的令牌时报错', () => {
  const flat = flatten(loadTokens())
  assert.throws(() => render(flat, { '--x': 'color-nope' }), /不存在的令牌/)
})

test('小程序令牌按 750 设计稿：px 数值翻倍，颜色不变（S14h-AC-06）', () => {
  const files = build({ write: false })
  assert.match(files['miniapp.css'], /--font-size-md: 28px;/)
  assert.match(files['miniapp.css'], /--shadow-card: 0 2px 4px rgba\(17, 24, 39, 0.06\);/)
  assert.match(files['miniapp.css'], /--color-brand: #3F51D8;/)
  assert.match(files['app.css'], /--font-size-md: 14px;/)
})
