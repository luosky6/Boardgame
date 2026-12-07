/** 门店地图的纯函数（S14b）：按楼层筛选、按种类排绘制顺序。 */

export interface MapElement {
  id: string
  kind: string
  ref_id?: string | null
  label?: string | null
  x: number
  y: number
  w: number
  h: number
  floor?: string
  shape?: string | null
  rotation?: number
}

/** 区域在最底层，然后墙、窗、门，再家具，文字最上 */
const LAYER: Record<string, number> = { ROOM: 0, WALL: 1, WINDOW: 2, DOOR: 2, SHELF: 3, DESK: 3, PLANT: 3, STAIRS: 3, TABLE: 4, LABEL: 5 }

/** 当前该显示哪层：选过且还存在就用它，否则第一层 */
export function currentFloor(floors: { code: string }[], picked?: string): string {
  if (picked && floors.some((f) => f.code === picked)) return picked
  return floors[0]?.code ?? '1F'
}

/** 某一层的元素，按绘制顺序排好（同层内保持原顺序） */
export function floorElements<T extends MapElement>(elements: T[], floor: string): T[] {
  return elements
    .map((e, i) => ({ e, i }))
    .filter(({ e }) => (e.floor ?? '1F') === floor)
    .sort((a, b) => (LAYER[a.e.kind] ?? 3) - (LAYER[b.e.kind] ?? 3) || a.i - b.i)
    .map(({ e }) => e)
}

// ---------- 立体地图（S14c）：把平面元素换成有高度的盒子，只算几何，颜色在样式表里用令牌变量 ----------
export const HEIGHT: Record<string, number> = {
  ROOM: 0,
  DOOR: 0,
  LABEL: 0,
  STAIRS: 0.3,
  TABLE: 0.9,
  DESK: 1.3,
  PLANT: 1.4,
  SHELF: 2.6,
  WINDOW: 2.2,
  WALL: 2.2
}

export interface Box3D {
  id: string
  kind: string
  ref_id?: string | null
  label?: string | null
  /** 以像素计的位置与尺寸（d 是在地面上的进深，h 是高度） */
  x: number
  y: number
  w: number
  d: number
  h: number
  rotation: number
  round: boolean
}

export function boxesOf(elements: MapElement[], floor: string, cell: number): Box3D[] {
  return floorElements(elements, floor).map((e) => ({
    id: e.id,
    kind: e.kind,
    ref_id: e.ref_id,
    label: e.label,
    x: e.x * cell,
    y: e.y * cell,
    w: e.w * cell,
    d: e.h * cell,
    h: Math.round((HEIGHT[e.kind] ?? 1) * cell),
    rotation: e.rotation ?? 0,
    round: e.kind === 'TABLE' && e.shape === 'ROUND'
  }))
}

/** 每层的空桌数（只算摆在这层地图上、状态 FREE 的桌） */
export function freeByFloor(
  elements: MapElement[],
  tables: { id: string; status: string }[]
): Record<string, number> {
  const free = new Set(tables.filter((t) => t.status === 'FREE').map((t) => t.id))
  const out: Record<string, number> = {}
  for (const e of elements) {
    const f = e.floor ?? '1F'
    out[f] = out[f] ?? 0
    if (e.kind === 'TABLE' && e.ref_id && free.has(e.ref_id)) out[f]++
  }
  return out
}

/** 立体 / 平面的选择存在本地；只认这两个值 */
export type MapView = '3d' | 'flat'
export const parseView = (v: unknown): MapView => (v === 'flat' ? 'flat' : '3d')

/** 桌子在哪个区域（同层、桌子中心落在区域矩形里），给桌位卡显示"2F 包厢 A" */
export function roomOf(elements: MapElement[], tableId: string): { floor: string; room?: string } | undefined {
  const t = elements.find((e) => e.kind === 'TABLE' && e.ref_id === tableId)
  if (!t) return undefined
  const floor = t.floor ?? '1F'
  const cx = t.x + t.w / 2
  const cy = t.y + t.h / 2
  const room = elements.find(
    (e) => e.kind === 'ROOM' && (e.floor ?? '1F') === floor && cx >= e.x && cx <= e.x + e.w && cy >= e.y && cy <= e.y + e.h
  )
  return { floor, room: room?.label ?? undefined }
}
