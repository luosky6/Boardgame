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
