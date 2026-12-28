import type { LessonScene } from '@boardgame/labels'

type BoardSpot = NonNullable<LessonScene['board']>['spots'][number]

/** 讲解动画的摆放（S31 §4a）：算出每一件东西在每个画面里的位置，换画面时才能从旧位置移到新位置 */
type Kind = 'card' | 'grid' | 'dice' | 'track' | 'item' | 'marker' | 'zone'
type Item = LessonScene['items'][number]
/** 位置和大小，单位是 750 设计稿的 px */
export interface Spot {
  x: number
  y: number
  w: number
  h: number
  /** 叠在一起时的上下次序 */
  z?: number
  /** 后面还有同名的，名称只写最后一件 */
  same?: boolean
  /** 只有大图有：立着还是有厚度，垫在下面的板块有多高（和宽度同单位） */
  solid?: BoardSpot['solid']
  lift?: number
  item: Item
}
export interface Piece {
  key: string
  kind: Kind
  /** 每个画面里的位置，没有出现是空 */
  at: (Spot | undefined)[]
  /** 这个画面里是不是换了位置或刚出现 */
  moved: boolean[]
}

export const TABLE_W = 600
const EMPTY: Item = { text: '·', tone: 'label' }
const isMarker = (x: Item) => !!x.hot && !/^[\d-]+$/.test(x.text)

type Row = { key: string; zone?: string; kind: Kind; spot: Spot }[]

/** 上面留给区域名称；牌和配件斜看时会往上探一点 */
const LABEL_H = 58

/** 牌库、弃牌堆里的牌叠成一摞 */
const PILE = /牌[库堆]$/ // i18n-exempt 认讲解里的区域名
/** 汉字算一个字宽，字母数字算半个 */
export const units = (s: string) => [...s].reduce((n, c) => n + (c > '\u2e80' ? 1 : 0.6), 0)

/** 一行区域平时一样宽；有的放不下时，向空着的区域借一些宽度 */
function slotWidths(row: Item[][], names: string[], need: (items: Item[]) => number): number[] {
  const even = TABLE_W / row.length
  const want = row.map((items, i) => Math.max(need(items), units(names[i]) * 24 + 24))
  if (want.every((v) => v <= even)) return want.map(() => even)
  const sum = want.reduce((a, b) => a + b, 0)
  if (sum >= TABLE_W) return want.map((v) => (v / sum) * TABLE_W)
  // 放不下的按需要给，其余的平分剩下的
  const tight = new Set<number>()
  for (;;) {
    const rest = (TABLE_W - want.reduce((a, v, i) => (tight.has(i) ? a + v : a), 0)) / (row.length - tight.size)
    const more = want.findIndex((v, i) => !tight.has(i) && v > rest)
    if (more < 0) return want.map((v, i) => (tight.has(i) ? v : rest))
    tight.add(more)
  }
}

/** 整张桌面：区域排成几行，东西放在自己的区域里；同名的东西换了区域就会移过去 */
function placeTable(zones: NonNullable<LessonScene['zones']>, hasArt: (name: string) => boolean): Row {
  // 行数少时放大，手机上看得清
  const rowH = zones.length === 1 ? 262 : zones.length === 2 ? 222 : 192
  const cardH = rowH - 82
  const cardW = Math.round(cardH * 0.709)
  return zones.flatMap((row, r): Row => {
    // 牌和配件最多缩到 0.66 倍，相同的可以叠起来，文字标签不缩也不叠
    const need = (items: Item[]) =>
      items.reduce((sum, x, i) => {
        const w = x.as === 'dice' ? 40 : x.as === 'item' && !hasArt(x.text) ? Math.min(150, units(x.text) * 24 + 24) : cardW * 0.66 * (items[i + 1]?.text === x.text ? 0.35 : 1)
        return sum + w + 4
      }, 28)
    const slots = slotWidths(row.map((z) => (PILE.test(z.name) ? z.items.slice(0, 1) : z.items)), row.map((z) => z.name), need)
    return row.flatMap((z, c): Row => {
      const slot = slots[c]
      const left = slots.slice(0, c).reduce((a, b) => a + b, 0)
      const top = r * (rowH + 12)
      const n = z.items.length
      const room = slot - 28
      const pile = PILE.test(z.name)
      // 骰子叠在一起看不清，放不下时缩小；牌放不下时叠着放
      const die = Math.min(60, (room + 8) / Math.max(1, n) - 8)
      const wide = (x: Item) => (x.as === 'dice' ? die : x.as === 'item' && !hasArt(x.text) ? Math.min(room, 150, units(x.text) * 24 + 24) : x.as === 'item' ? Math.max(cardW, units(x.text) * 18 + 12) : cardW)
      const sizes = z.items.map(wide)
      // 还有空位时配件放宽一些：钞票、股票这类横图才看得清
      const pics = z.items.filter((x) => x.as === 'item' && hasArt(x.text)).length
      const spare = Math.max(0, room - sizes.reduce((a, b) => a + b + 8, 0)) / Math.max(1, pics)
      z.items.forEach((x, i) => x.as === 'item' && hasArt(x.text) && (sizes[i] = Math.max(sizes[i], Math.min(cardW * 1.5, sizes[i] + spare))))
      // 放不下时先让相同的叠起来（骰子不叠），再一起缩小，最后才互相遮住；没图的文字标签不缩
      const twin = z.items.map((x, i) => x.as !== 'dice' && i + 1 < n && z.items[i + 1].text === x.text && z.items[i + 1].down === x.down)
      const total = (list: number[]) => list.reduce((a, b) => a + b, 0)
      const label = (i: number) => z.items[i].as === 'item' && !hasArt(z.items[i].text)
      const gaps = twin.map((t, i) => (i === n - 1 ? 0 : pile ? 0 : t ? Math.min(8, Math.max(-0.65 * sizes[i], (room - total(sizes) - 4 * (n - 1)) / Math.max(1, twin.filter(Boolean).length))) : 4))
      const fixed = total(sizes.filter((_, i) => label(i)))
      const loose = total(sizes) + total(gaps) - fixed
      const scale = pile || loose <= 0 ? 1 : Math.min(1, Math.max(0.66, (room - fixed) / loose))
      sizes.forEach((v, i) => !label(i) && (sizes[i] = v * scale))
      gaps.forEach((v, i) => (gaps[i] = v * scale))
      const over = pile ? 0 : Math.min(0, room - total(sizes) - total(gaps)) / Math.max(1, n - 1)
      const sum = total(sizes) + total(gaps) + over * (n - 1)
      let x = left + (slot - (pile ? cardW + 4 * (n - 1) : sum)) / 2
      const mat = { key: `zone:${z.name}`, kind: 'zone' as const, spot: { x: left + 4, y: top, w: slot - 8, h: rowH, item: { ...EMPTY, text: z.name } } }
      return [
        mat,
        ...z.items.map((item, i): Row[number] => {
          const kind = item.as ?? 'card'
          const w = sizes[i]
          const h = kind === 'dice' ? w : label(i) ? cardH : cardH * scale
          const spot = { x, y: top + LABEL_H + (cardH + 12 - h) / 2 - (pile ? i * 3 : 0), z: i, w, h, item, same: gaps[i] + over < 0 && twin[i] }
          x += pile ? 4 : w + gaps[i] + over
          return { key: `${kind}:${item.text}`, zone: z.name, kind, spot }
        })
      ]
    })
  })
}

/** 同名的东西有好几件时认清是哪一件：先认留在原区域的，再认换了区域的，剩下的是新来的 */
function follow(rows: Row[]) {
  const count: Record<string, number> = {}
  let before: { id: string; key: string; zone?: string }[] = []
  for (const row of rows) {
    const now = row.filter((p) => p.zone !== undefined).map((p) => ({ p, id: p.key, zone: p.zone, key: '' }))
    for (const same of [true, false])
      for (const x of now) {
        if (x.key) continue
        const i = before.findIndex((b) => b.id === x.id && (!same || b.zone === x.zone))
        if (i >= 0) x.key = before.splice(i, 1)[0].key
      }
    for (const x of now) {
      if (!x.key) {
        count[x.id] = (count[x.id] ?? 0) + 1
        x.key = `${x.id}:${count[x.id]}`
      }
      x.p.key = x.key
    }
    before = now
  }
}

function place({ kind, items, zones }: LessonScene, hasArt: (name: string) => boolean): Row {
  if (kind === 'table') return placeTable(zones ?? [], hasArt)
  if (kind === 'board') return [] // 大图另外显示，见 Board.tsx
  const seen: Record<string, number> = {}
  // 格子和轨道按位置认，牌、骰子和配件按名称认
  const key = (x: Item, i: number) => {
    if (kind === 'grid' || kind === 'track') return `${kind}${i}`
    seen[x.text] = (seen[x.text] ?? 0) + 1
    return `${kind}:${x.text}:${seen[x.text]}`
  }
  const n = items.length
  if (kind === 'item') {
    const perRow = n > 5 ? Math.ceil(n / Math.ceil(n / 6)) : n
    const out: Row = []
    for (let r = 0; r * perRow < n; r++) {
      const row = items.slice(r * perRow, (r + 1) * perRow)
      const arrows = row.filter((x) => x.tone === 'arrow').length
      const w = Math.min(150, (TABLE_W - arrows * 48) / Math.max(1, row.length - arrows))
      let x = (TABLE_W - arrows * 48 - w * (row.length - arrows)) / 2
      row.forEach((item) => {
        const width = item.tone === 'arrow' ? 48 : w
        out.push({ key: key(item, 0), kind, spot: { x, y: r * 156, w: width, h: 150, item } })
        x += width
      })
    }
    return out
  }
  const size = kind === 'card' ? 112 : 76
  const h = kind === 'card' ? 156 : 76
  // 放不下时：牌叠着放，格子缩小
  const step = Math.min(size + (kind === 'card' ? 18 : 8), kind === 'card' ? (TABLE_W - size) / Math.max(1, n - 1) : TABLE_W / n)
  const w = kind === 'card' ? size : Math.min(size, step - 6)
  const left = (TABLE_W - step * (n - 1) - w) / 2
  return items.flatMap((item, i): Row => {
    const spot = { x: left + i * step, y: 0, w, h: kind === 'card' ? h : w, item }
    if (kind !== 'track' || !isMarker(item)) return [{ key: key(item, i), kind, spot }]
    // 轨道上的指示物单独算一件，才能沿着轨道移动
    return [
      { key: key(item, i), kind, spot: { ...spot, item: EMPTY } },
      { key: `marker:${item.text}`, kind: 'marker', spot: { ...spot, item } }
    ]
  })
}

export function layoutScene(frames: LessonScene[], hasArt: (name: string) => boolean = () => false): { pieces: Piece[]; height: number } {
  const rows = frames.map((f) => place(f, hasArt))
  follow(rows)
  const tall = rows.map((r) => Math.max(0, ...r.map((p) => p.spot.y + p.spot.h)))
  const height = Math.max(...tall)
  const pieces = new Map<string, Piece>()
  rows.forEach((row, f) => {
    for (const p of row) {
      const piece = pieces.get(p.key) ?? { key: p.key, kind: p.kind, at: frames.map(() => undefined), moved: [] }
      piece.at[f] = { ...p.spot, y: p.spot.y + (height - tall[f]) / 2 }
      pieces.set(p.key, piece)
    }
  })
  for (const p of pieces.values()) p.moved = moves(p.at)
  return { pieces: [...pieces.values()], height }
}

const moves = (at: Piece['at']) => at.map((a, i) => !!a && i > 0 && (at[i - 1]?.x !== a.x || at[i - 1]?.y !== a.y))

/** 大图上的东西：同名的按出现次序认，换了坐标就移过去 */
export const THICK = 0.18 // 板块厚度占宽度的比例
export function layoutBoard(frames: LessonScene[]): { pieces: Piece[]; bases: string[] } {
  const pieces = new Map<string, Piece>()
  frames.forEach((f, i) => {
    const seen: Record<string, number> = {}
    for (const [z, s] of (f.board?.spots ?? []).entries()) {
      seen[s.text] = (seen[s.text] ?? 0) + 1
      const key = `${s.text}:${seen[s.text]}`
      const piece = pieces.get(key) ?? { key, kind: 'item' as const, at: frames.map(() => undefined), moved: [] }
      // 放在厚板块上的东西要垫高，不然会陷进板块里
      const under = (f.board?.spots ?? []).slice(0, z).filter((b) => b.solid === 'thick' && Math.abs(b.x - s.x) < b.size / 2 && Math.abs(b.y - s.y) < b.size / 2)
      piece.at[i] = { x: s.x, y: s.y, w: s.size, h: s.size, z, solid: s.solid, lift: under.reduce((n, b) => n + b.size * THICK, 0), item: s }
      pieces.set(key, piece)
    }
  })
  for (const p of pieces.values()) p.moved = moves(p.at)
  return { pieces: [...pieces.values()], bases: [...new Set(frames.flatMap((f) => (f.board ? [f.board.base] : [])))] }
}

/** 没出现的东西停在哪里：还没登场的在它要去的位置，退场的留在原位 */
export function spotAt(p: Piece, frame: number): { spot: Spot; state: 'on' | 'before' | 'after' } {
  const now = p.at[frame]
  if (now) return { spot: now, state: 'on' }
  const last = p.at.slice(0, frame).filter(Boolean).pop()
  return last ? { spot: last, state: 'after' } : { spot: p.at.find(Boolean)!, state: 'before' }
}
