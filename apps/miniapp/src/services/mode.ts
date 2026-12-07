import { nav, storage } from '@/adapters'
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

/**
 * 店长后台（Web，SPEC §4）：店长在小程序里也能一键打开。地址由构建变量 TARO_APP_ADMIN_URL 决定：
 * 部署时与 H5 同源（/admin/），本机开发时后台在 5173 端口。
 */
export const ADMIN_URL = process.env.TARO_APP_ADMIN_URL || '/admin/'
export const isManager = (staff?: { role_code: string } | null) => staff?.role_code === 'manager'
export const openAdmin = () => nav.web(ADMIN_URL)
