import type { LessonScene } from '@boardgame/labels'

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
  item: Item
}
export interface Piece {
  key: string
  kind: Kind
  /** 每个画面里的位置，没有出现是空 */
  at: (Spot | undefined)[]
}

export const TABLE_W = 600
const EMPTY: Item = { text: '·', tone: 'label' }
const isMarker = (x: Item) => !!x.hot && !/^[\d-]+$/.test(x.text)

type Row = { key: string; zone?: string; kind: Kind; spot: Spot }[]

const ROW_H = 192
/** 上面留给区域名称；牌和配件斜看时会往上探一点 */
const LABEL_H = 58

/** 牌库、弃牌堆里的牌叠成一摞 */
const PILE = /牌[库堆]$/ // i18n-exempt 认讲解里的区域名
/** 汉字算一个字宽，字母数字算半个 */
export const units = (s: string) => [...s].reduce((n, c) => n + (c > '\u2e80' ? 1 : 0.6), 0)

/** 整张桌面：区域排成几行，东西放在自己的区域里；同名的东西换了区域就会移过去 */
function placeTable(zones: NonNullable<LessonScene['zones']>, hasArt: (name: string) => boolean): Row {
  return zones.flatMap((row, r): Row => {
    const slot = TABLE_W / row.length
    return row.flatMap((z, c): Row => {
      const left = c * slot
      const top = r * (ROW_H + 12)
      const n = z.items.length
      const room = slot - 28
      const pile = PILE.test(z.name)
      // 骰子叠在一起看不清，放不下时缩小；牌放不下时叠着放
      const die = Math.min(60, (room + 8) / Math.max(1, n) - 8)
      const wide = (x: Item) => (x.as === 'dice' ? die : x.as === 'item' && !hasArt(x.text) ? Math.min(room, 150, units(x.text) * 24 + 24) : x.as === 'item' ? Math.max(78, units(x.text) * 18 + 12) : 78)
      const sizes = z.items.map(wide)
      const sum = sizes.reduce((a, b) => a + b, 0)
      const gap = pile ? 0 : Math.min(8, (room - sum) / Math.max(1, n - 1))
      let x = left + (slot - (pile ? 78 + 4 * (n - 1) : sum + gap * (n - 1))) / 2
      const mat = { key: `zone:${z.name}`, kind: 'zone' as const, spot: { x: left + 4, y: top, w: slot - 8, h: ROW_H, item: { ...EMPTY, text: z.name } } }
      return [
        mat,
        ...z.items.map((item, i): Row[number] => {
          const kind = item.as ?? 'card'
          const w = sizes[i]
          const h = kind === 'dice' ? w : 110
          const spot = { x, y: top + LABEL_H + (122 - h) / 2 - (pile ? i * 3 : 0), z: i, w, h, item }
          x += pile ? 4 : w + gap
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
      const piece = pieces.get(p.key) ?? { key: p.key, kind: p.kind, at: frames.map(() => undefined) }
      piece.at[f] = { ...p.spot, y: p.spot.y + (height - tall[f]) / 2 }
      pieces.set(p.key, piece)
    }
  })
  return { pieces: [...pieces.values()], height }
}

/** 没出现的东西停在哪里：还没登场的在它要去的位置，退场的留在原位 */
export function spotAt(p: Piece, frame: number): { spot: Spot; state: 'on' | 'before' | 'after' } {
  const now = p.at[frame]
  if (now) return { spot: now, state: 'on' }
  const last = p.at.slice(0, frame).filter(Boolean).pop()
  return last ? { spot: last, state: 'after' } : { spot: p.at.find(Boolean)!, state: 'before' }
}
