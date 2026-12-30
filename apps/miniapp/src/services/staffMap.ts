/** S-01 店员版平面图的纯函数（S14d）：按楼层裁剪地图、放大桌子、算统计和状态色。只算几何，颜色在样式表里。 */
import { t } from '@boardgame/i18n'
import type { MapElement } from './floorMap'

export interface MapBox {
  id: string
  kind: string
  ref_id?: string | null
  label?: string | null
  /** 画布内的位置与尺寸（设计稿单位） */
  x: number
  y: number
  w: number
  h: number
  round: boolean
}

export interface StaffMap {
  width: number
  height: number
  tables: MapBox[]
  fixtures: MapBox[]
  /** 桌况里有、但这层地图上没摆的桌（在任何楼层都没摆的才算） */
  unplaced: string[]
}

export interface StaffMapOptions {
  /** 空白处每格多少单位（S14h 起是 750 设计稿单位，渲染时用 layout.px 换算，随屏幕缩放） */
  cell: number
  /** 桌子最小宽高，保证放得下桌号、一行玩家标记和 +1 */
  minW: number
  minH: number
  /** 画布四周留白 */
  pad: number
  /** 画布最好不超过的宽度（放不下时先压空白，空白每格最少 freeMin，再不够才横向滚动） */
  fitW: number
  freeMin: number
}

/** 手机屏宽 750 减去页面左右边距 */
export const STAFF_MAP_DEFAULT: StaffMapOptions = { cell: 32, minW: 200, minH: 288, pad: 12, fitW: 686, freeMin: 2 }

/** 以实际可用宽度（750 设计单位）增加横向空间，保持纵向比例与拖放命中坐标一致。 */
export function mapOptions(width: number): StaffMapOptions {
  if (width <= STAFF_MAP_DEFAULT.fitW) return STAFF_MAP_DEFAULT
  const fitW = Math.floor(width)
  return { ...STAFF_MAP_DEFAULT, fitW, minW: Math.min(400, Math.floor(fitW * 0.28)) }
}

const FIXTURE_KINDS = new Set(['ROOM', 'WALL', 'WINDOW', 'DOOR', 'SHELF', 'DESK', 'PLANT', 'STAIRS', 'LABEL'])
const ORDER: Record<string, number> = { ROOM: 0, WALL: 1, WINDOW: 2, DOOR: 2, SHELF: 3, DESK: 3, PLANT: 3, STAIRS: 3, LABEL: 5 }

/**
 * 一个方向的分段映射（S14h）：所有元素的边把这一轴切成小段；有桌子盖住的段放大到每张桌都够最小尺寸，
 * 空白段（走道、墙、货架）按 cell 画，超出 fit 时只压空白段（每格不少于 freeMin）。映射单调，
 * 原图不重叠的东西放大后也不重叠，大片空白不会把桌子挤出屏幕。
 */
function axisMap(spans: [number, number][], tables: [number, number][], cell: number, min: number, fit: number, freeMin: number) {
  const bps = [...new Set(spans.flat())].sort((p, q) => p - q)
  const segs = bps.slice(0, -1).map((a, i) => {
    const b = bps[i + 1]
    return { a, b, len: (b - a) * cell, table: tables.some(([ta, tb]) => ta <= a && tb >= b) }
  })
  // 每张桌盖住的段按比例放大到够最小尺寸；放大一张可能让共用段的另一张也够了，反复几遍直到都满足
  for (let pass = 0; pass < 8; pass++) {
    let changed = false
    for (const [ta, tb] of tables) {
      const mine = segs.filter((g) => g.a >= ta && g.b <= tb)
      const sum = mine.reduce((n, g) => n + g.len, 0)
      if (sum > 0 && sum < min - 1e-6) {
        for (const g of mine) g.len *= min / sum
        changed = true
      }
    }
    if (!changed) break
  }
  const total = segs.reduce((n, g) => n + g.len, 0)
  if (total > fit) {
    const tableSum = segs.filter((g) => g.table).reduce((n, g) => n + g.len, 0)
    const free = total - tableSum
    const k = free > 0 ? Math.max(0, (fit - tableSum) / free) : 1
    for (const g of segs) if (!g.table) g.len = Math.max((g.b - g.a) * Math.min(freeMin, cell), g.len * k)
  }
  const at = new Map<number, number>()
  let pos = 0
  at.set(bps[0], 0)
  for (const g of segs) at.set(g.b, (pos += g.len))
  return (v: number) => at.get(v) ?? 0
}

export function staffMapLayout(
  elements: MapElement[],
  floor: string,
  tableIds: string[],
  opts: StaffMapOptions = STAFF_MAP_DEFAULT
): StaffMap {
  const { cell, minW, minH, pad, fitW, freeMin } = opts
  const known = new Set(tableIds)
  const placedAnywhere = new Set(elements.filter((e) => e.kind === 'TABLE' && e.ref_id).map((e) => e.ref_id as string))
  const unplaced = tableIds.filter((id) => !placedAnywhere.has(id))
  const here = elements.filter((e) => (e.floor ?? '1F') === floor && (e.kind !== 'TABLE' || (e.ref_id && known.has(e.ref_id))))
  if (here.length === 0) return { width: 0, height: 0, tables: [], fixtures: [], unplaced }

  const tables = here.filter((e) => e.kind === 'TABLE' && e.w > 0 && e.h > 0)
  const fx = axisMap(here.map((e) => [e.x, e.x + e.w]), tables.map((e) => [e.x, e.x + e.w]), cell, minW, fitW - pad * 2, freeMin)
  const fy = axisMap(here.map((e) => [e.y, e.y + e.h]), tables.map((e) => [e.y, e.y + e.h]), cell, minH, Infinity, freeMin)
  const boxes = here.map((e) => {
    const x = fx(e.x)
    const y = fy(e.y)
    return {
      id: e.id,
      kind: e.kind,
      ref_id: e.ref_id,
      label: e.label,
      x: Math.round(x + pad),
      y: Math.round(y + pad),
      w: Math.round(fx(e.x + e.w) - x),
      h: Math.round(fy(e.y + e.h) - y),
      round: e.kind === 'TABLE' && e.shape === 'ROUND'
    }
  })
  return {
    width: Math.round(Math.max(...here.map((e) => fx(e.x + e.w))) + pad * 2),
    height: Math.round(Math.max(...here.map((e) => fy(e.y + e.h))) + pad * 2),
    tables: boxes.filter((b) => b.kind === 'TABLE'),
    fixtures: boxes.filter((b) => FIXTURE_KINDS.has(b.kind)).sort((a, b) => (ORDER[a.kind] ?? 3) - (ORDER[b.kind] ?? 3)),
    unplaced
  }
}

export type TableTone = 'free' | 'busy' | 'held' | 'alert' | 'off'

interface ToneTable {
  service_status: string
  session_id: string | null
  over_capacity: boolean
  held?: unknown
  seats: { status: string }[]
}

/** 桌子状态色：停用 > 超员或有人结账中 > 使用中 > 预定 > 空闲 */
export function tableTone(tb: ToneTable): TableTone {
  if (tb.service_status === 'MAINTENANCE') return 'off'
  if (tb.session_id && (tb.over_capacity || tb.seats.some((s) => s.status === 'QUOTED'))) return 'alert'
  if (tb.session_id) return 'busy'
  if (tb.held) return 'held'
  return 'free'
}

/** S50：确认前只提示人数，不把桌位建议容量当上限。结账中的玩家仍在桌上。 */
export function registrationInfo(table: ToneTable & { capacity: number }, count: number, can: (permission: string) => boolean) {
  const status = table.service_status !== 'IN_SERVICE' ? 'OFF' : table.session_id ? 'BUSY' : table.held ? 'HELD' : 'FREE'
  const existing = table.seats.length
  const over = table.capacity > 0 && existing + count > table.capacity
  const allowed = status !== 'OFF' && can('ses.seat.add') && (status === 'BUSY' || can('ses.table.lock'))
  return { status, existing, over, allowed }
}

/** 这里只知道有没有绑定账号，不能从有账号推断有效会员资格。 */
export function bindingText(bindings: boolean[]): string {
  const linked = bindings.filter(Boolean).length
  return t('{{count}} 人（已绑定 {{linked}}，未绑定 {{guests}}）', { count: bindings.length, linked, guests: bindings.length - linked })
}

/** 在店人数、空桌数（无会话且未停用）、总桌数 */
export function boardStats(tables: ToneTable[]): { people: number; free: number; total: number } {
  return {
    people: tables.reduce((n, tb) => n + tb.seats.length, 0),
    free: tables.filter((tb) => !tb.session_id && tb.service_status !== 'MAINTENANCE').length,
    total: tables.length
  }
}

/** 浮条文字："已选 2 位 · 跨 T2、T5" */
export function pickedText(picked: { tableId: string }[], codeOf: (tableId: string) => string): string {
  const codes = [...new Set(picked.map((p) => p.tableId))].map(codeOf)
  const joined = codes.join(t('、'))
  return t('已选 {{n}} 位 · {{codes}}', { n: picked.length, codes: codes.length > 1 ? t('跨 {{codes}}', { codes: joined }) : joined })
}

export type BoardView = 'map' | 'list'
export const parseBoardView = (v: unknown): BoardView => (v === 'list' ? 'list' : 'map')
