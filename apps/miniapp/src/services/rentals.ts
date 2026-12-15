import type { components } from '@boardgame/api-client'
import { t } from '@boardgame/i18n'
import { call } from '@/services/api'

export type Rental = components['schemas']['RentalOut']
export type RentalSettings = components['schemas']['RentalSettings']
export type RentalQuote = components['schemas']['RentalQuote']
export type Condition = components['schemas']['RentalReturnIn']['condition']

const API = '/api/v1/gam'

export { RENTAL_STATUS, COMPONENT_CONDITION as CONDITION } from '@boardgame/labels'


export const isOpen = (r: Rental) => r.status === 'PENDING' || r.status === 'ACTIVE' || r.status === 'OVERDUE'

/** 押金状态文字（金额 0 表示不收） */
export function depositText(r: Rental): string {
  if (!r.deposit_fen) return t('不收押金')
  if (r.deposit_forfeited) return t('已没收')
  if (r.deposit_refunded_fen > 0) return t('已退回')
  if (r.deposit_status === 'PAID') return t('已付')
  if (r.deposit_status === 'VOIDED') return t('已作废')
  return t('待付')
}

/** S12b：租借。租出、归还等都由店员操作，金额全部后端算。 */
export const rentals = {
  settings: () => call<RentalSettings>(`${API}/rental-settings`),
  // 店员
  create: (body: { copy_id: string; identity_code: string; days: number; note?: string | null }) =>
    call<Rental>(`${API}/rentals`, { method: 'POST', body }),
  list: (view: 'open' | 'recent', copyId?: string) =>
    call<Rental[]>(`${API}/rentals?view=${view}${copyId ? `&copy_id=${copyId}` : ''}`),
  get: (id: string) => call<Rental>(`${API}/rentals/${id}`),
  cancel: (id: string, reason: string) => call<Rental>(`${API}/rentals/${id}/cancel`, { method: 'POST', body: { reason } }),
  extend: (id: string, days: number, version: number) =>
    call<Rental>(`${API}/rentals/${id}/extend`, { method: 'POST', body: { days, version } }),
  quote: (id: string) => call<RentalQuote>(`${API}/rentals/${id}/return-quote`, { method: 'POST' }),
  giveBack: (id: string, body: { condition: Condition; note: string | null; damage_fen: number; version: number }) =>
    call<Rental>(`${API}/rentals/${id}/return`, { method: 'POST', body }),
  lost: (id: string, body: { reason: string; damage_fen: number; version: number }) =>
    call<Rental>(`${API}/rentals/${id}/lost`, { method: 'POST', body }),
  // 顾客
  mine: () => call<Rental[]>(`${API}/me/rentals`)
}
