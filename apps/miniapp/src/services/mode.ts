import { storage } from '@/adapters'
import { ROUTES } from '@/routes'

/**
 * 顾客 / 店员模式（IA §1）：有店员身份默认进店员工作台，否则进顾客首页；
 * 店员切换过模式后记住上次的选择。没有店员身份时一律是顾客模式。
 */
export type Mode = 'customer' | 'staff'

const KEY = 'app.mode'

export const getSavedMode = (): Mode | undefined => storage.get<Mode>(KEY) || undefined
export const setMode = (mode: Mode) => storage.set(KEY, mode)
export const homeOf = (mode: Mode) => (mode === 'staff' ? ROUTES.staff.S01Tables : ROUTES.customer.C01Home)

export function modeFor(isStaff: boolean): Mode {
  if (!isStaff) return 'customer'
  return getSavedMode() ?? 'staff'
}
