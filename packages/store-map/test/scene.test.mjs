import assert from 'node:assert/strict'
import test from 'node:test'
import { chipText, fitScene, floorElements, floorScene, layoutMap, normSpin, PAWN, PERSPECTIVE, RING, sideView, turnUpright, wallSide } from '../src/index.ts'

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
  // 平面图正中（标签都压在桌子、前台、楼梯上，不伸出房间）
  assert.ok(Math.abs(flat.dx) < 1e-9 && Math.abs(flat.dy) < 1e-9)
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

/** 按 CSS 的算法（透视原点在容器中心，平移也过透视）把每层房间的角投到屏幕，返回整张图的上下左右 */
function screenFrame(rooms, width, height) {
  let l = Infinity
  let r = -Infinity
  let t = Infinity
  let b = -Infinity
  for (const room of rooms) {
    const [, tx, ty] = room.transform.match(/translate\(([-\d.e]+)px, ([-\d.e]+)px\)/).map(Number)
    const rx = Number(room.transform.match(/rotateX\(([-\d.]+)deg\)/)?.[1] ?? 0)
    const rz = Number(room.transform.match(/rotateZ\(([-\d.]+)deg\)/)?.[1] ?? 0)
    const s = Number(room.transform.match(/scale3d\(([-\d.e]+)/)[1])
    const A = (rz * Math.PI) / 180
    const B = (rx * Math.PI) / 180
    for (const x0 of [-room.width / 2, room.width / 2])
      for (const y0 of [-room.height / 2, room.height / 2])
        for (const z0 of rx ? [-6, 34] : [0]) {
          let [x, y, z] = [x0 * s, y0 * s, z0 * s]
          ;[x, y] = [x * Math.cos(A) - y * Math.sin(A), x * Math.sin(A) + y * Math.cos(A)]
          ;[y, z] = [y * Math.cos(B) - z * Math.sin(B), y * Math.sin(B) + z * Math.cos(B)]
          const k = PERSPECTIVE / (PERSPECTIVE - z)
          l = Math.min(l, (x + tx) * k + width / 2)
          r = Math.max(r, (x + tx) * k + width / 2)
          t = Math.min(t, (y + ty) * k + height / 2)
          b = Math.max(b, (y + ty) * k + height / 2)
        }
  }
  return { l, r, t, b }
}

test('S14h-AC-08 透视下下层房间的前角也不出框（地图不压到下面的图例）', () => {
  const m = { cols: 40, rows: 24, floors: [{ code: '1F' }, { code: '2F' }], elements: els, tables }
  for (const [width, height] of [
    [358, 520],
    [402, 520],
    [1100, 520]
  ])
    for (const spin of [0, 45, 120, -90]) {
      const f = screenFrame(layoutMap(m, { level: 'all', tilt: true, width, height, spin }), width, height)
      assert.ok(f.t >= 0 && f.b <= height && f.l >= 0 && f.r <= width, `${width}×${height} 转 ${spin}°：${JSON.stringify(f)}`)
      // 上下留白差不多（居中）
      assert.ok(Math.abs(f.t - (height - f.b)) < 4, `${f.t} / ${height - f.b}`)
    }
})

test('S14h-AC-12 拖动旋转：默认视角矮墙是 S、E；转半圈后换成 N、W；只画朝镜头的立面；标签跟着反转', () => {
  const at = (spin) => sideView(-32 + spin)
  assert.deepEqual(at(0).low, { N: false, S: true, W: false, E: true })
  assert.deepEqual(at(180).low, { N: true, S: false, W: true, E: false })
  // 朝镜头的立面总是两面（或正对时一面），且对边不会同时可见
  for (const spin of [0, 30, 90, 150, 200, 300]) {
    const f = at(spin).faces
    assert.ok(!(f.N && f.S) && !(f.E && f.W))
    // 正前方（屏幕下方）那侧一定是矮墙
    const front = Object.keys(f).filter((k) => f[k])
    assert.ok(front.some((k) => at(spin).low[k]), `转 ${spin}°`)
  }
  assert.equal(normSpin(270), -90)
  assert.equal(normSpin(-190), 170)

  const m = { cols: 40, rows: 24, floors: [{ code: '1F' }], elements: els, tables }
  const [r] = layoutMap(m, { level: '1F', tilt: true, width: 1100, height: 560, spin: 90 })
  assert.ok(r.transform.includes('rotateZ(58deg)'))
  assert.equal(r.bz, '-58deg')
  assert.ok(r.pieces.some((p) => p.chip && p.style.transform.includes('var(--m3-bz')))
  // 平面图不转
  const [flat] = layoutMap(m, { level: '1F', tilt: false, width: 1100, height: 560, spin: 90 })
  assert.ok(!flat.transform.includes('rotateZ'))
})

test('S14h-AC-12 手势：横向拖动才转图，竖向让给滚动，轻点不算拖动', async () => {
  const { spinGesture, SPIN_PER_PX } = await import('../src/index.ts')
  let spin = 10
  const g = spinGesture(
    () => spin,
    (d) => (spin = d)
  )
  g.start(100, 100)
  assert.equal(g.move(103, 101), false)
  assert.equal(g.end(), false)
  assert.equal(spin, 10)
  g.start(100, 100)
  assert.equal(g.move(140, 105), true)
  assert.ok(Math.abs(spin - (10 + 40 * SPIN_PER_PX)) < 1e-9)
  assert.equal(g.end(), true)
  g.start(100, 100)
  assert.equal(g.move(102, 130), false)
  assert.equal(g.move(160, 130), false)
  assert.equal(g.end(), false)
})

test('S14h-AC-12 楼层签挂在最靠前的房间角：默认西南角，转半圈换到东北角', async () => {
  const { frontCorner } = await import('../src/index.ts')
  assert.deepEqual(frontCorner(192, 320, -32), [20, 316])
  assert.deepEqual(frontCorner(192, 320, 148), [172, 4])
})

test('S14h-AC-13 平面图：桌号直接写在桌面正中、颜色即状态、字号随桌面，不带气泡；标签在最上层且透视位移抵掉', () => {
  const m = { cols: 40, rows: 24, floors: [{ code: '1F' }], elements: els, tables }
  const [r] = layoutMap(m, { level: '1F', tilt: false, width: 1100, height: 560 })
  const nums = r.pieces.filter((p) => p.chip?.num)
  assert.equal(nums.length, els.filter((e) => e.kind === 'TABLE' && e.floor !== '2F').length)
  // 平面图不再有带状态字的桌签气泡
  assert.ok(!r.pieces.some((p) => p.chip?.bg && tables.some((t) => t.short_code === p.chip.code)))
  const t = els.find((e) => e.kind === 'TABLE')
  const n = nums.find((c) => c.chip.code === tables.find((x) => x.id === t.ref_id).short_code)
  assert.equal(n.chip.num.color, RING[tables.find((x) => x.id === t.ref_id).status][0])
  assert.deepEqual([n.style.width, n.style.height], [`${t.w * 8}px`, `${t.h * 8}px`])
  assert.ok(n.chip.size >= 8 && n.chip.size <= Math.min(18, t.w * 8 * 0.4))
  const s = Number(r.transform.match(/scale3d\(([-\d.e]+)/)[1])
  const k = PERSPECTIVE / (PERSPECTIVE - 40 * s)
  for (const c of r.pieces.filter((p) => p.chip?.num || p.chip?.bg)) {
    const [ox, oy, oz] = c.style.transform.match(/translate3d\(([-\d.e]+)px, ([-\d.e]+)px, ([-\d.e]+)px\)/).slice(1).map(Number)
    assert.equal(oz, 40)
    const ax = parseFloat(c.style.left) + (c.chip.num ? parseFloat(c.style.width) / 2 : 50) - r.width / 2
    const ay = parseFloat(c.style.top) + (c.chip.num ? parseFloat(c.style.height) / 2 : 13) - r.height / 2
    assert.ok(Math.abs(k * (ax + ox) - ax) < 1e-6 && Math.abs(k * (ay + oy) - ay) < 1e-6)
  }
})

test('S14h-AC-14 在桌人数画成匿名棋子：前 N 把椅子变蓝并有小人，超过座位数不多画；平面图也画', () => {
  const t = { id: 'x', short_code: 'T9', status: 'BUSY', capacity: 4, people: 3 }
  const el = [{ id: 'e', kind: 'TABLE', ref_id: 'x', x: 2, y: 2, w: 5, h: 3 }]
  // 棋子：上下同色（每个小块都用棋子的珊瑚红），和座位颜色不同
  const count = (pieces) => pieces.filter((p) => p.kids?.length === 2 && p.kids.every((k) => k.background.includes(PAWN[0]))).length
  for (const tilt of [true, false]) {
    assert.equal(count(floorScene(el, [t], { cell: 8, cols: 20, rows: 20, tilt, chips: true, ground: true })), 3)
    assert.equal(count(floorScene(el, [{ ...t, people: 9 }], { cell: 8, cols: 20, rows: 20, tilt, chips: true, ground: true })), 4)
    assert.equal(count(floorScene(el, [{ ...t, people: 0, status: 'FREE' }], { cell: 8, cols: 20, rows: 20, tilt, chips: true, ground: true })), 0)
  }
  const pieces = floorScene(el, [t], { cell: 8, cols: 20, rows: 20, tilt: true, chips: true, ground: true })
  assert.equal(pieces.filter((p) => p.style.background === '#A9B4F2').length, 3)
})
