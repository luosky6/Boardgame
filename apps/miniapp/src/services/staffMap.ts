/** S-01 店员版平面图的纯函数（S14d）：按楼层裁剪地图、放大桌子、算统计和状态色。只算几何，颜色在样式表里。 */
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
  /** 每格最少多少单位（S14h 起是 750 设计稿单位，渲染时用 layout.px 换算，随屏幕缩放） */
  cell: number
  /** 桌子最小宽高，保证放得下桌号、一行玩家标记和 +1 */
  minW: number
  minH: number
  /** 画布四周留白 */
  pad: number
  /** 每格最多放大到 cell 的几倍；个别特别小的桌超出时再单独按中心放大 */
  maxScale: number
}

export const STAFF_MAP_DEFAULT: StaffMapOptions = { cell: 32, minW: 200, minH: 184, pad: 16, maxScale: 4 }

const FIXTURE_KINDS = new Set(['ROOM', 'WALL', 'WINDOW', 'DOOR', 'SHELF', 'DESK', 'PLANT', 'STAIRS', 'LABEL'])
const ORDER: Record<string, number> = { ROOM: 0, WALL: 1, WINDOW: 2, DOOR: 2, SHELF: 3, DESK: 3, PLANT: 3, STAIRS: 3, LABEL: 5 }

export function staffMapLayout(
  elements: MapElement[],
  floor: string,
  tableIds: string[],
  opts: StaffMapOptions = STAFF_MAP_DEFAULT
): StaffMap {
  const { cell, minW, minH, pad, maxScale } = opts
  const known = new Set(tableIds)
  const placedAnywhere = new Set(elements.filter((e) => e.kind === 'TABLE' && e.ref_id).map((e) => e.ref_id as string))
  const unplaced = tableIds.filter((id) => !placedAnywhere.has(id))
  const here = elements.filter((e) => (e.floor ?? '1F') === floor && (e.kind !== 'TABLE' || (e.ref_id && known.has(e.ref_id))))
  if (here.length === 0) return { width: 0, height: 0, tables: [], fixtures: [], unplaced }

  // 横、纵两个方向分别整体放大到"最小的桌也够最小尺寸"（S14h）：整体缩放保持相对位置，原图不重叠这里就不重叠。
  // 只有放大倍数到上限后仍不够的小桌，才按中心单独放大（可能碰到旁边，属于地图本身画得太挤）
  const tables = here.filter((e) => e.kind === 'TABLE' && e.w > 0 && e.h > 0)
  const axis = (need: number) => Math.min(cell * maxScale, Math.max(cell, need))
  const sx = tables.length ? axis(Math.max(...tables.map((e) => minW / e.w))) : cell
  const sy = tables.length ? axis(Math.max(...tables.map((e) => minH / e.h))) : cell
  const raw = here.map((e) => {
    let w = e.w * sx
    let h = e.h * sy
    let x = e.x * sx
    let y = e.y * sy
    if (e.kind === 'TABLE') {
      const nw = Math.max(w, minW)
      const nh = Math.max(h, minH)
      x -= (nw - w) / 2
      y -= (nh - h) / 2
      w = nw
      h = nh
    }
    return { e, x, y, w, h }
  })
  // 裁到外接范围（含放大后的桌子），四周留白
  const left = Math.min(...raw.map((r) => r.x)) - pad
  const top = Math.min(...raw.map((r) => r.y)) - pad
  const right = Math.max(...raw.map((r) => r.x + r.w)) + pad
  const bottom = Math.max(...raw.map((r) => r.y + r.h)) + pad
  const boxes = raw.map(({ e, x, y, w, h }) => ({
    id: e.id,
    kind: e.kind,
    ref_id: e.ref_id,
    label: e.label,
    x: Math.round(x - left),
    y: Math.round(y - top),
    w: Math.round(w),
    h: Math.round(h),
    round: e.kind === 'TABLE' && e.shape === 'ROUND'
  }))
  return {
    width: Math.round(right - left),
    height: Math.round(bottom - top),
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
export function tableTone(t: ToneTable): TableTone {
  if (t.service_status === 'MAINTENANCE') return 'off'
  if (t.session_id && (t.over_capacity || t.seats.some((s) => s.status === 'QUOTED'))) return 'alert'
  if (t.session_id) return 'busy'
  if (t.held) return 'held'
  return 'free'
}

/** 在店人数、空桌数（无会话且未停用）、总桌数 */
export function boardStats(tables: ToneTable[]): { people: number; free: number; total: number } {
  return {
    people: tables.reduce((n, t) => n + t.seats.length, 0),
    free: tables.filter((t) => !t.session_id && t.service_status !== 'MAINTENANCE').length,
    total: tables.length
  }
}

/** 浮条文字："已选 2 位 · 跨 T2、T5" */
export function pickedText(picked: { tableId: string }[], codeOf: (tableId: string) => string): string {
  const codes = [...new Set(picked.map((p) => p.tableId))].map(codeOf)
  return `已选 ${picked.length} 位 · ${codes.length > 1 ? '跨 ' : ''}${codes.join('、')}`
}

export type BoardView = 'map' | 'list'
export const parseBoardView = (v: unknown): BoardView => (v === 'list' ? 'list' : 'map')
