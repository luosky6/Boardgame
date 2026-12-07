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
