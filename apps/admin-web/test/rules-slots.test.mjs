// M-06 规则页回归：挂载点 ref 必须是稳定的 setter。
// 内联箭头函数当 ref 且里面 setState，会每次渲染换新 ref 导致 "Maximum update depth exceeded"。
// 测试框架里没有 DOM（无 jsdom、不能新增依赖），所以这里只做源码级检查。
import assert from 'node:assert/strict'
import { readFileSync } from 'node:fs'
import { test } from 'node:test'

const src = readFileSync(new URL('../src/pages/rules/index.tsx', import.meta.url), 'utf8')

test('规则页挂载点 ref 用稳定的 setter，不用内联函数', () => {
  assert.ok(src.includes('ref={setActionsEl}'))
  assert.ok(src.includes('ref={setAsideEl}'))
  assert.ok(!/ref=\{\s*\(/.test(src), '不要把内联箭头函数写在 ref 上')
})
