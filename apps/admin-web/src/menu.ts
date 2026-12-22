import type { Schemas } from './api'

/**
 * 后台菜单（S28b，ADR 0015）。名称、图标、顺序、是否显示、所需权限点都在后端 `iam.menu` 表里，
 * 这里只登记"编号 → 路径"，页面组件按编号在 main.tsx 登记。
 * 编号见 docs/ui/information-architecture.md §3；新增菜单要同时写迁移，后端测试会核对两边一致。
 */
export const MENU_PATHS = {
  'M-01': 'overview',
  'M-02': 'analytics',
  'M-03': 'floor',
  'M-04': 'store',
  'M-05': 'games',
  'M-06': 'rules',
  'M-07': 'members',
  'M-08': 'finance',
  'M-09': 'staff',
  'M-10': 'templates',
  'M-11': 'data-quality',
  'M-12': 'audit',
  'M-13': 'system',
  'M-14': 'devices',
  WORKBENCH: 'agent'
} as const

export type MenuCode = keyof typeof MENU_PATHS
export type MenuItem = Schemas['MyMenuOut']

/** 只留前端登记过页面的菜单；没登记的不显示，在控制台警告 */
export function knownMenus(items: MenuItem[]): MenuItem[] {
  return items.filter((m) => {
    const ok = Object.hasOwn(MENU_PATHS, m.code)
    if (!ok) console.warn(`菜单 ${m.code} 没有登记页面，已跳过`)
    return ok
  })
}

const CACHE_KEY = 'admin.menus'
type Store = Pick<Storage, 'getItem' | 'setItem' | 'removeItem'>

export const clearMenuCache = (store: Store) => store.removeItem(CACHE_KEY)

function readCache(store: Store, userId: string): MenuItem[] | undefined {
  try {
    const saved = JSON.parse(store.getItem(CACHE_KEY) ?? 'null') as { user: string; items: MenuItem[] } | null
    return saved?.user === userId && Array.isArray(saved.items) ? saved.items : undefined
  } catch {
    return undefined
  }
}

/** 读菜单；接口失败时用同一个人本次登录里上次成功的，没有才报错（spec §7） */
export async function loadMenus(fetchMenus: () => Promise<MenuItem[]>, store: Store, userId: string): Promise<MenuItem[]> {
  try {
    const items = knownMenus(await fetchMenus())
    store.setItem(CACHE_KEY, JSON.stringify({ user: userId, items }))
    return items
  } catch (e) {
    const cached = readCache(store, userId)
    if (cached) return cached
    throw e
  }
}
