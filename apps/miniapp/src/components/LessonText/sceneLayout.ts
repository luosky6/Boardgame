import type { LessonScene } from '@boardgame/labels'

/** 讲解动画的摆放（S31 §4a）：算出每一件东西在每个画面里的位置，换画面时才能从旧位置移到新位置 */
type Kind = LessonScene['kind'] | 'marker'
type Item = LessonScene['items'][number]
/** 位置和大小，单位是 750 设计稿的 px */
export interface Spot {
  x: number
  y: number
  w: number
  h: number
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

type Row = { key: string; kind: Kind; spot: Spot }[]

function place({ kind, items }: LessonScene): Row {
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

export function layoutScene(frames: LessonScene[]): { pieces: Piece[]; height: number } {
  const rows = frames.map(place)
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
