import assert from 'node:assert/strict'
import test from 'node:test'
import { chipText, fitScene, floorElements, floorScene, layoutMap, turnUpright, wallSide } from '../src/index.ts'

const els = [
  { id: 'wn', kind: 'WALL', x: 0, y: 0, w: 40, h: 1, floor: '1F' },
  { id: 'ws', kind: 'WALL', x: 0, y: 23, w: 40, h: 1, floor: '1F' },
  { id: 'ww', kind: 'WALL', x: 0, y: 1, w: 1, h: 22, floor: '1F' },
  { id: 'we', kind: 'WALL', x: 39, y: 1, w: 1, h: 22, floor: '1F' },
  { id: 'wi', kind: 'WALL', x: 10, y: 12, w: 8, h: 1, floor: '1F' },
  { id: 'a', kind: 'TABLE', ref_id: 'T1', x: 3, y: 3, w: 5, h: 5, floor: '1F' },
  { id: 'b', kind: 'TABLE', ref_id: 'T2', x: 20, y: 4, w: 3, h: 3, floor: '1F', shape: 'ROUND' },
  { id: 'c', kind: 'TABLE', ref_id: 'T3', x: 3, y: 3, w: 4, h: 4, floor: '2F' }
]
const tables = [
  { id: 'T1', short_code: 'T1', status: 'BUSY', capacity: 4 },
  { id: 'T2', short_code: 'T2', status: 'FREE', capacity: 2 },
  { id: 'T3', short_code: 'T3', status: 'HELD', capacity: 6 }
]
const opts = { cell: 8, cols: 40, rows: 24, tilt: true, chips: true, ground: true }

test('S14h-AC-07 外墙按所在边区分：北、西是高墙，南、东是矮墙沿，不贴边的是隔墙', () => {
  assert.deepEqual(
    els.filter((e) => e.kind === 'WALL').map((e) => wallSide(e, 40, 24)),
    ['N', 'S', 'W', 'E', '']
  )
})

test('S14c-AC-03 / S14h-AC-07 只画当前楼层的桌；每张桌一个可点的桌面、一个状态光圈和一个桌签，椅子数等于容量', () => {
  const ps = floorScene(floorElements(els, '1F'), tables, opts)
  assert.deepEqual(ps.filter((p) => p.table).map((p) => p.table), ['T1', 'T2'])
  const chips = ps.filter((p) => p.chip && p.chip.bg)
  assert.deepEqual(chips.map((p) => p.chip.code), ['T1', 'T2'])
  // 光圈颜色跟状态走：在用蓝、空闲绿
  const rings = ps.filter((p) => String(p.style.border ?? '').includes('solid'))
  assert.equal(rings.length, 2)
  assert.match(rings[0].style.border, /#3F51D8/)
  assert.match(rings[1].style.border, /#22A06B/)
  // 椅子：圆角 3px 的方椅 4 把（方桌）+ 圆椅 2 把（圆桌）
  const seats = ps.filter((p) => p.style.transform === 'translateZ(6px)')
  assert.equal(seats.length, 4 + 2)
})

test('S14h-AC-07 叠放视图不画桌签；选中的桌光圈加粗', () => {
  const ps = floorScene(floorElements(els, '1F'), tables, { ...opts, chips: false, picked: 'T1' })
  assert.equal(ps.filter((p) => p.chip && p.chip.bg).length, 0)
  assert.ok(ps.some((p) => String(p.style.border ?? '').startsWith('3px solid #3F51D8')))
})

test('S14h-AC-07 小桌在用时桌签只写桌号，其他状态写状态', () => {
  assert.equal(chipText('BUSY', true), '')
  assert.equal(chipText('BUSY', false), '使用中')
  assert.equal(chipText('FREE', true), '空闲')
})

test('S14h-AC-08 横向的店顺时针竖过来：位置、尺寸对调，北墙变东墙', () => {
  const up = turnUpright(els, 24)
  const north = up.find((e) => e.id === 'wn')
  assert.deepEqual([north.x, north.y, north.w, north.h], [23, 0, 1, 40])
  assert.equal(wallSide(north, 24, 40), 'E')
  const a = up.find((e) => e.id === 'a')
  assert.deepEqual([a.x, a.y, a.w, a.h], [16, 3, 5, 5])
})

test('S14h-AC-08 缩放后整张图（含透视、楼层高度）放得进容器并居中；叠放时层间高度随可用高度撑开', () => {
  const one = fitScene({ cols: 24, rows: 40, cell: 8, levels: 1, tilt: true, width: 358, maxH: 560, maxScale: 1.9 })
  assert.ok(one.scale > 0 && one.scale <= 1.9)
  const short = fitScene({ cols: 24, rows: 40, cell: 8, levels: 2, tilt: true, width: 358, maxH: 420, maxScale: 1.9 })
  const tall = fitScene({ cols: 24, rows: 40, cell: 8, levels: 2, tilt: true, width: 358, maxH: 640, maxScale: 1.9 })
  // 屏幕越高，两层分得越开；为拉开距离缩放最多让出 3%
  assert.ok(tall.gap > short.gap, `${tall.gap} > ${short.gap}`)
  assert.ok(tall.scale >= short.scale * 0.96)
  // 层间高度在 0.45~1.3 倍进深之间
  assert.ok(tall.gap <= 320 * 1.3 + 1e-6 && short.gap >= 320 * 0.45 - 1e-6)
  const flat = fitScene({ cols: 24, rows: 40, cell: 8, levels: 1, tilt: false, width: 358, maxH: 560, maxScale: 1.9 })
  // 平面图左右居中；上方给最上一排桌签留了位置，所以整体略往下
  assert.equal(flat.dx, 0)
  assert.ok(flat.dy > 0)
})

test('S14h-AC-08 整张图：全店叠放每层一个场景、上层更高、只有楼层签；单层有桌签；窄屏把横向的店竖过来', () => {
  const m = { cols: 40, rows: 24, floors: [{ code: '1F', name: '一楼' }, { code: '2F', name: '二楼' }], elements: els, tables }
  const all = layoutMap(m, { level: 'all', tilt: false, width: 358, height: 480 })
  assert.deepEqual(all.map((r) => r.code), ['1F', '2F'])
  // 叠放总是立体；上层抬得更高（translate 的 y 更小）
  assert.ok(all.every((r) => r.transform.includes('rotateX')))
  const dy = all.map((r) => Number(r.transform.match(/translate\([^,]+, ([-\d.]+)px\)/)[1]))
  assert.ok(dy[1] < dy[0])
  assert.deepEqual(all.map((r) => r.tag.text), ['一楼 · 空 1', '二楼 · 空 0'])
  assert.ok(all.every((r) => !r.pieces.some((p) => p.chip && p.chip.bg && p.chip.code.startsWith('T'))))
  // 竖过来：房间宽 24 格、高 40 格
  assert.deepEqual([all[0].width, all[0].height], [24 * 8, 40 * 8])

  const one = layoutMap(m, { level: '1F', tilt: false, width: 1100, height: 560 })
  assert.equal(one.length, 1)
  assert.ok(!one[0].transform.includes('rotateX'))
  assert.equal(one[0].tag, undefined)
  assert.deepEqual([one[0].width, one[0].height], [40 * 8, 24 * 8])
  assert.ok(one[0].pieces.some((p) => p.chip && p.chip.code === 'T1'))
})
