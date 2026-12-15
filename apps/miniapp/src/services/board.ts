import { t } from '@boardgame/i18n'

/**
 * 桌况页的纯逻辑（不依赖平台，便于单元测试）：选择集合、换桌确认文案。
 */

export interface PickedSeat {
  id: string
  tableId: string
  name: string
}

/** 点选玩家：已选则取消，否则加入 */
export function toggle(selected: PickedSeat[], seat: PickedSeat): PickedSeat[] {
  return selected.some((s) => s.id === seat.id) ? selected.filter((s) => s.id !== seat.id) : [...selected, seat]
}

export interface MoveTarget {
  code: string
  free: boolean
  activeCount: number
  capacity: number
}

/**
 * S-04 换桌确认文案。目标是空桌会自动锁桌；超过容量只提示不拒绝。
 * 返回 undefined 表示没有可移动的玩家（都已在目标桌）。
 */
export function moveText(
  seats: PickedSeat[],
  targetTableId: string,
  target: MoveTarget,
  /** 移走后会变空、自动释放的原桌编号 */
  emptied: string[] = []
): string | undefined {
  const moving = seats.filter((s) => s.tableId !== targetTableId)
  if (!moving.length) return undefined
  const parts = [t('把 {{names}} 移到 {{code}}', { names: moving.map((s) => s.name).join(t('、')), code: target.code })]
  if (target.free) parts.push(t('该桌空闲，将自动锁桌'))
  const after = target.activeCount + moving.length
  if (after > target.capacity) parts.push(t('移入后 {{after}} 人，超过建议人数 {{cap}}', { after, cap: target.capacity }))
  if (emptied.length) parts.push(t('{{codes}} 将释放', { codes: emptied.join(t('、')) }))
  parts.push(t('计时不中断'))
  return parts.join(t('；'))
}
