import type { components } from '@boardgame/api-client'
import { N_, t } from '@boardgame/i18n'
import { call, type CallOptions } from './api'

/** S27b 门店助手卡片：指定幂等键和请求编号 */
type Via = Pick<CallOptions, 'idempotencyKey' | 'requestId'>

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
  ON_SHELF: N_('在架'),
  ON_TABLE: N_('在桌'),
  TO_RESHELVE: N_('待归位'),
  INSPECTION: N_('检查中'),
  MAINTENANCE: N_('维修中'),
  RETIRED: N_('已退役'),
  RENTED: N_('已租出')
}

/**
 * 店员端可以做的状态变更（退役只在后台做，需要 gam.catalog.manage）——与后端状态机一致，最终以后端校验为准。
 * 登记在桌、归位走单独的接口（S6）。
 */
export const STAFF_TRANSITIONS: Record<CopyStatus, { to: CopyStatus; label: string }[]> = {
  ON_SHELF: [
    { to: 'INSPECTION', label: N_('送检') },
    { to: 'MAINTENANCE', label: N_('送修') }
  ],
  ON_TABLE: [{ to: 'MAINTENANCE', label: N_('送修（游玩中损坏）') }],
  TO_RESHELVE: [{ to: 'INSPECTION', label: N_('送检') }],
  INSPECTION: [
    { to: 'ON_SHELF', label: N_('上架') },
    { to: 'MAINTENANCE', label: N_('送修') }
  ],
  MAINTENANCE: [{ to: 'ON_SHELF', label: N_('上架') }],
  RETIRED: [],
  RENTED: [] // 租出、归还只在 S-15 租借管理
}

export const players = (info: { min_players: number; max_players: number }) =>
  info.min_players === info.max_players
    ? t('{{count}} 人', { count: info.min_players })
    : t('{{min}}~{{max}} 人', { min: info.min_players, max: info.max_players })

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

export const MAINT_KIND: Record<Maintenance['kind'], string> = { REPAIR: N_('修补'), PARTS: N_('补配件'), CLEAN: N_('清洁'), OTHER: N_('其他') }

/** 在桌、归位（S6）。登记、归位都要用户在页面里点按确认，扫码只打开页面（硬性规则 7）。 */
export const placement = {
  place: (copyId: string, body: { table_id?: string; correct?: boolean }) =>
    call<PlaceOut>(`/api/v1/gam/copies/${copyId}/place`, { method: 'POST', body }),
  reshelve: (ids: string[], via?: Via) => call<{ reshelved: number }>('/api/v1/gam/copies/reshelve', { method: 'POST', body: { copy_ids: ids }, ...via }),
  ofTable: (tableId: string) => call<Placement[]>(`/api/v1/gam/placements?table_id=${tableId}`),
  mine: () => call<MyTableGames>('/api/v1/gam/me/placements'),
  toReshelveCount: () => call<{ count: number }>('/api/v1/gam/copies/to-reshelve/count')
}

export type Floor = components['schemas']['FloorOut']
export type FloorTable = components['schemas']['FloorTable']
export type Wish = components['schemas']['WishOut']

/** 桌位公开状态文字（S10b，C-01 / M-01） */
export const FLOOR_STATUS: Record<FloorTable['status'], string> = {
  FREE: N_('空闲'),
  BUSY: N_('使用中'),
  HELD: N_('已预留'),
  OFF: N_('停用')
}

/** 在店状态与想玩清单（S10b，GAM-12）。在店状态不需要登录；想玩清单需要登录。 */
export const gam = {
  floor: () => call<Floor>('/api/v1/gam/floor', { public: true }),
  wishlist: () => call<Wish[]>('/api/v1/gam/me/wishlist'),
  wish: (titleId: string, via?: Via) => call<void>(`/api/v1/gam/me/wishlist/${titleId}`, { method: 'PUT', ...via }),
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
