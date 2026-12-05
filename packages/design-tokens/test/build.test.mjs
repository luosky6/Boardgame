import assert from 'node:assert/strict'
import { test } from 'node:test'
import { build, flatten, loadTokens, render } from '../src/build.mjs'

test('所有映射都引用存在的令牌，并生成三份文件', () => {
  const files = build({ write: false })
  assert.deepEqual(Object.keys(files).sort(), ['app.css', 'nutui.css', 'tdesign.css'])
  assert.match(files['nutui.css'], /--nutui-color-primary: var\(--color-brand, #0052d9\);/)
  assert.match(files['tdesign.css'], /--td-brand-color: var\(--color-brand/)
  assert.match(files['app.css'], /--color-table-available:/)
})

test('引用不存在的令牌时报错', () => {
  const flat = flatten(loadTokens())
  assert.throws(() => render(flat, { '--x': 'color-nope' }), /不存在的令牌/)
})
