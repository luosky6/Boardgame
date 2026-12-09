import assert from 'node:assert/strict'
import test from 'node:test'
import { artOf, BADGE_ART, badgeArtUri, DEFAULT_ART_BY_KIND } from '../src/index.ts'

test('每个素材都有中文名、用途和合法的 SVG 形状', () => {
  for (const [name, art] of Object.entries(BADGE_ART)) {
    assert.match(name, /^[a-z][a-z0-9-]{1,23}$/)
    assert.ok(art.label && art.hint, name)
    assert.match(art.paths, /^<(path|circle|rect|ellipse)\b/, name)
    assert.ok(!/fill="|stroke="|style=/.test(art.paths), `${name} 不能自带颜色`)
    assert.ok(badgeArtUri(name).startsWith('url("data:image/svg+xml;utf8,'), name)
  }
})

test('四种徽章类型都有默认素材；不认识的素材名回落到默认', () => {
  for (const kind of ['VISITS', 'TITLES_PLAYED', 'MECHANIC', 'RATINGS']) assert.ok(DEFAULT_ART_BY_KIND[kind] in BADGE_ART)
  assert.equal(artOf('magnifier', 'MECHANIC'), 'magnifier')
  assert.equal(artOf('nope', 'VISITS'), 'stamp')
  assert.equal(artOf(null, 'OTHER'), 'star')
})

test('奖章：级别配色、外形、圆点、三级装饰、光泽只在要求时出现', async () => {
  const { medalSvg, medalTone, MEDAL_COLORS } = await import('../src/index.ts')
  assert.equal(medalTone(0, 3), 'off')
  assert.equal(medalTone(1, 1), 'brand')
  assert.deepEqual([1, 2, 3].map((t) => medalTone(t, 3)), ['bronze', 'silver', 'gold'])
  const gold = medalSvg({ icon: 'meeple', kind: 'TITLES_PLAYED', tier: 3, levels: 3 })
  assert.ok(gold.includes(MEDAL_COLORS.gold.ring) && gold.includes('Q'), '金色、六边形')
  assert.equal((gold.match(/<circle /g) || []).length, 3, '三颗圆点')
  assert.ok(gold.includes('fill-opacity=".55"'), '三级有绶带')
  assert.ok(!gold.includes('linearGradient'), '默认平涂')
  assert.ok(medalSvg({ kind: 'RATINGS', tier: 3, levels: 3, sheen: true }).includes('linearGradient'))
  const single = medalSvg({ kind: 'VISITS', tier: 1, levels: 1 })
  assert.ok(single.includes(MEDAL_COLORS.brand.ring) && !single.includes('fill-opacity'), '单级主色、无绶带')
  assert.ok(medalSvg({ kind: 'VISITS', tier: 0, levels: 3 }).includes(MEDAL_COLORS.off.ring), '未获得置灰')
})
