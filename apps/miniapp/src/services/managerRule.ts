import { dictLabel } from '@boardgame/labels'
import { t, toShanghai } from '@boardgame/i18n'

/** 店长模式（S20）的纯函数：营业日折算、桌况格子的样式与文字，便于测试。 */

/** 服务端时间 → 上海时区的日期（YYYY-MM-DD）；上海无夏令时，固定 +8 小时 */
export function shanghaiDay(serverTime: string): string {
  return toShanghai(Date.parse(serverTime)).toISOString().slice(0, 10)
}

export type TableState = 'FREE' | 'BUSY' | 'CHECKOUT' | 'MAINTENANCE'

/** 桌况格子：样式（与桌位状态色一致）与下方的小字 */
export function tableCell(state: string, players: number): { tone: string; note: string } {
  if (state === 'BUSY') return { tone: 'busy', note: t('{{count}} 人', { count: players }) }
  if (state === 'CHECKOUT') return { tone: 'checkout', note: t('待结账') }
  if (state === 'MAINTENANCE') return { tone: 'off', note: dictLabel('str.floor_status', 'OFF') }
  return { tone: 'free', note: dictLabel('str.floor_status', 'FREE') }
}

/** 服务端时间 → 上海时区的时分（HH:MM） */
export function shanghaiTime(serverTime: string): string {
  return toShanghai(Date.parse(serverTime)).toISOString().slice(11, 16)
}
