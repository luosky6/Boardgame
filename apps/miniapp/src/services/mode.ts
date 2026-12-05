import { storage } from '@/adapters'
import { ROUTES } from '@/routes'

/** 顾客 / 店员模式。S1 只是占位：S2 起按登录用户是否有店员身份决定默认模式（IA §1）。 */
export type Mode = 'customer' | 'staff'

const KEY = 'app.mode'

export const getMode = (): Mode => storage.get<Mode>(KEY) ?? 'customer'
export const setMode = (mode: Mode) => storage.set(KEY, mode)
export const homeOf = (mode: Mode) => (mode === 'staff' ? ROUTES.staff.S01Tables : ROUTES.customer.C01Home)
