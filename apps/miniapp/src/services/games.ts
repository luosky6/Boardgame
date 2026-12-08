import type { components } from '@boardgame/api-client'
import { call } from './api'

export type TitleBrief = components['schemas']['TitleBrief']
export type TitleDetail = components['schemas']['TitleDetail']
export type Term = components['schemas']['TermOut']
export type CopyOut = components['schemas']['CopyOut']
export type CopyDetail = components['schemas']['CopyDetail']
export type CopyPublic = components['schemas']['CopyPublic']
export type CopyStatus = CopyOut['status']
export type Placement = components['schemas']['PlacementOut']
export type MyTableGames = components['schemas']['MyTableGames']
export type PlaceOut = components['schemas']['PlaceOut']
export type Maintenance = components['schemas']['MaintenanceOut']

export const COPY_STATUS: Record<CopyStatus, string> = {
  ON_SHELF: '在架',
  ON_TABLE: '在桌',
  TO_RESHELVE: '待归位',
  INSPECTION: '检查中',
  MAINTENANCE: '维修中',
  RETIRED: '已退役',
  RENTED: '已租出'
}

/**
 * 店员端可以做的状态变更（退役只在后台做，需要 gam.catalog.manage）——与后端状态机一致，最终以后端校验为准。
 * 登记在桌、归位走单独的接口（S6）。
 */
export const STAFF_TRANSITIONS: Record<CopyStatus, { to: CopyStatus; label: string }[]> = {
  ON_SHELF: [
    { to: 'INSPECTION', label: '送检' },
    { to: 'MAINTENANCE', label: '送修' }
  ],
  ON_TABLE: [{ to: 'MAINTENANCE', label: '送修（游玩中损坏）' }],
  TO_RESHELVE: [{ to: 'INSPECTION', label: '送检' }],
  INSPECTION: [
    { to: 'ON_SHELF', label: '上架' },
    { to: 'MAINTENANCE', label: '送修' }
  ],
  MAINTENANCE: [{ to: 'ON_SHELF', label: '上架' }],
  RETIRED: [],
  RENTED: [] // 租出、归还只在 S-15 租借管理
}

export const players = (t: { min_players: number; max_players: number }) =>
  t.min_players === t.max_players ? `${t.min_players} 人` : `${t.min_players}~${t.max_players} 人`

export const stars = (n: number) => '★'.repeat(n) + '☆'.repeat(5 - n)

/** 拼查询串：数组参数重复写 key（FastAPI 的列表参数格式） */
export function query(params: Record<string, string | number | string[] | undefined>): string {
  const parts: string[] = []
  for (const [k, v] of Object.entries(params)) {
    if (v === undefined || v === '') continue
    for (const item of Array.isArray(v) ? v : [v]) parts.push(`${k}=${encodeURIComponent(String(item))}`)
  }
  return parts.length ? `?${parts.join('&')}` : ''
}

export const MAINT_KIND: Record<Maintenance['kind'], string> = { REPAIR: '修补', PARTS: '补配件', CLEAN: '清洁', OTHER: '其他' }

/** 在桌、归位（S6）。登记、归位都要用户在页面里点按确认，扫码只打开页面（硬性规则 7）。 */
export const placement = {
  place: (copyId: string, body: { table_id?: string; correct?: boolean }) =>
    call<PlaceOut>(`/api/v1/gam/copies/${copyId}/place`, { method: 'POST', body }),
  reshelve: (ids: string[]) => call<{ reshelved: number }>('/api/v1/gam/copies/reshelve', { method: 'POST', body: { copy_ids: ids } }),
  ofTable: (tableId: string) => call<Placement[]>(`/api/v1/gam/placements?table_id=${tableId}`),
  mine: () => call<MyTableGames>('/api/v1/gam/me/placements'),
  toReshelveCount: () => call<{ count: number }>('/api/v1/gam/copies/to-reshelve/count')
}

export type Floor = components['schemas']['FloorOut']
export type FloorTable = components['schemas']['FloorTable']
export type Wish = components['schemas']['WishOut']

/** 桌位公开状态文字（S10b，C-01 / M-01） */
export const FLOOR_STATUS: Record<FloorTable['status'], string> = {
  FREE: '空闲',
  BUSY: '使用中',
  HELD: '已预留',
  OFF: '停用'
}

/** 在店状态与想玩清单（S10b，GAM-12）。在店状态不需要登录；想玩清单需要登录。 */
export const gam = {
  floor: () => call<Floor>('/api/v1/gam/floor'),
  wishlist: () => call<Wish[]>('/api/v1/gam/me/wishlist'),
  wish: (titleId: string) => call<void>(`/api/v1/gam/me/wishlist/${titleId}`, { method: 'PUT' }),
  unwish: (titleId: string) => call<void>(`/api/v1/gam/me/wishlist/${titleId}`, { method: 'DELETE' })
}

export type LibraryHome = components['schemas']['LibraryHome']
export type ShowcaseItem = components['schemas']['ShowcaseItem']
export type RatePrompt = components['schemas']['RatePrompt']

/** 桌游库首页与顾客评分（S16） */
export const library = {
  home: () => call<LibraryHome>('/api/v1/gam/library-home'),
  rate: (titleId: string, n: number) => call<void>(`/api/v1/gam/titles/${titleId}/my-rating`, { method: 'PUT', body: { stars: n } }),
  unrate: (titleId: string) => call<void>(`/api/v1/gam/titles/${titleId}/my-rating`, { method: 'DELETE' }),
  ratePrompt: () => call<RatePrompt>('/api/v1/gam/me/rate-prompt')
}
