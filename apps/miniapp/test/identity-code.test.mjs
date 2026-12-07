// S14a-AC-02、S14a-AC-03（AC-04 在浏览器验证）：底部导航"会员码"的去向、弹层刷新与停止（纯函数）。
import assert from 'node:assert/strict'
import { test } from 'node:test'
import { CODE_REFRESH_MS, codeTabAction, secondsLeft, startCodeRefresh } from '../src/services/identityCode.ts'
import { iconUri } from '../src/components/Icon/paths.ts'

function fakeClock() {
  const timers = new Map()
  let next = 1
  return {
    setInterval: (fn, ms) => {
      timers.set(next, { fn, ms })
      return next++
    },
    clearInterval: (id) => timers.delete(id),
    fire: () => [...timers.values()].forEach((t) => t.fn()),
    timers
  }
}

test('S14a-AC-03 未登录点会员码去登录页；已登录弹层', () => {
  assert.equal(codeTabAction(false), 'login')
  assert.equal(codeTabAction(true), 'sheet')
})

test('S14a-AC-02 打开立刻取码，按 50 秒周期刷新；关闭后不再请求', () => {
  const clock = fakeClock()
  let calls = 0
  const stop = startCodeRefresh(() => calls++, clock)
  assert.equal(calls, 1)
  assert.equal([...clock.timers.values()][0].ms, CODE_REFRESH_MS)
  assert.equal(CODE_REFRESH_MS, 50_000)
  clock.fire()
  assert.equal(calls, 2)
  stop()
  assert.equal(clock.timers.size, 0)
  clock.fire()
  assert.equal(calls, 2)
})

test('剩余秒数向上取整，过期后为 0', () => {
  const now = Date.parse('2026-12-07T10:00:00Z')
  assert.equal(secondsLeft('2026-12-07T10:00:59.200Z', now), 60)
  assert.equal(secondsLeft('2026-12-07T10:00:30Z', now), 30)
  assert.equal(secondsLeft('2026-12-07T09:59:00Z', now), 0)
})

test('图标是遮罩用的 SVG 数据 URI', () => {
  const uri = iconUri('qr')
  assert.match(uri, /^url\("data:image\/svg\+xml;utf8,/)
  assert.ok(decodeURIComponent(uri).includes('viewBox="0 0 24 24"'))
})
