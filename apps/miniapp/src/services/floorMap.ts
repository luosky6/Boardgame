/** 门店地图的纯函数（S14b）：当前楼层、每层空桌、视图选择、桌子所在区域。按楼层排绘制顺序和立体场景在 @boardgame/store-map。 */

import type { MapElement } from '@boardgame/store-map'

export { floorElements, type MapElement } from '@boardgame/store-map'

/** 当前该显示哪层：选过且还存在就用它，否则第一层 */
export function currentFloor(floors: { code: string }[], picked?: string): string {
  if (picked && floors.some((f) => f.code === picked)) return picked
  return floors[0]?.code ?? '1F'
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
