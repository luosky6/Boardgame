import { nav, storage } from '@/adapters'
import { ROUTES } from '@/routes'
import { pickMode, type Mode } from './modeRule'

export type { Mode }

/**
 * 顾客 / 店员 / 店长模式（IA §1，S20）：有店员身份默认进店员工作台，否则进顾客首页；
 * 切换过模式后记住上次的选择。规则见 modeRule.ts。
 */

const KEY = 'app.mode'

export const getSavedMode = (): Mode | undefined => storage.get<Mode>(KEY) || undefined
export const setMode = (mode: Mode) => storage.set(KEY, mode)
export const homeOf = (mode: Mode) =>
  mode === 'manager' ? ROUTES.manager.M01Overview : mode === 'staff' ? ROUTES.staff.S01Tables : ROUTES.customer.C01Home

export const modeFor = (staff?: { role_code: string } | null): Mode => pickMode(getSavedMode(), staff)

/** 切换模式并进入该模式首页 */
export function switchMode(mode: Mode) {
  setMode(mode)
  nav.reLaunch(homeOf(mode))
}

/**
 * 店长后台（Web，SPEC §4）：店长在小程序里也能一键打开。地址由构建变量 TARO_APP_ADMIN_URL 决定：
 * 部署时与 H5 同源（/admin/），本机开发时后台在 5173 端口。
 */
export const ADMIN_URL = process.env.TARO_APP_ADMIN_URL || '/admin/'
export const isManager = (staff?: { role_code: string } | null) => staff?.role_code === 'manager'
/** path：后台模块路径（如 finance），店长模式 M-04 的「电脑」入口用 */
export const openAdmin = (path = '') => nav.web(ADMIN_URL + path)
