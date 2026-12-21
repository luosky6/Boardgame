// S25-AC-04：每种强调色的对比度够用；默认值和令牌文件一致。
import assert from 'node:assert/strict'
import { test } from 'node:test'
import { ACCENTS, accentVars, isAccent } from '../src/accents.ts'
import { flatten, loadTokens } from '../src/build.mjs'

const lum = (hex) => {
  const [r, g, b] = [1, 3, 5].map((i) => parseInt(hex.slice(i, i + 2), 16) / 255).map((v) => (v <= 0.03928 ? v / 12.92 : ((v + 0.055) / 1.055) ** 2.4))
  return 0.2126 * r + 0.7152 * g + 0.0722 * b
}
const contrast = (a, b) => {
  const [x, y] = [lum(a), lum(b)].sort((m, n) => n - m)
  return (x + 0.05) / (y + 0.05)
}

for (const [name, c] of Object.entries(ACCENTS)) {
  test(`S25-AC-04 ${name} 对比度 ≥ 4.5`, () => {
    for (const [fg, bg] of [['#FFFFFF', c.brand], ['#FFFFFF', c.dark], [c.brand, c.light], [c.brand, '#F4F6FA']]) assert.ok(contrast(fg, bg) >= 4.5, `${fg} / ${bg} = ${contrast(fg, bg).toFixed(2)}`)
  })
}

test('S25-AC-04 默认靛蓝和 tokens.json 一致', () => {
  const flat = flatten(loadTokens())
  for (const [k, v] of Object.entries(accentVars('indigo'))) assert.equal(flat[k.slice(2)], v)
  assert.ok(!isAccent('toString') && !isAccent(undefined) && isAccent('cyan'))
})
