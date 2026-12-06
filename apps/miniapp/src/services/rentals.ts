import type { components } from '@boardgame/api-client'
import { call } from '@/services/api'

export type Rental = components['schemas']['RentalOut']
export type RentalSettings = components['schemas']['RentalSettings']
export type RentalQuote = components['schemas']['RentalQuote']
export type Condition = components['schemas']['RentalReturnIn']['condition']

const API = '/api/v1/gam'

export const RENTAL_STATUS: Record<Rental['status'], string> = {
  PENDING: '待付押金',
  ACTIVE: '租借中',
  OVERDUE: '已逾期',
  RETURNED: '已归还',
  CANCELLED: '已取消',
  LOST: '已丢失'
}

export const CONDITION: Record<Condition, string> = { OK: '完好', MISSING: '缺件', DAMAGED: '损坏' }

export const isOpen = (r: Rental) => r.status === 'PENDING' || r.status === 'ACTIVE' || r.status === 'OVERDUE'

/** 押金状态文字（金额 0 表示不收） */
export function depositText(r: Rental): string {
  if (!r.deposit_fen) return '不收押金'
  if (r.deposit_forfeited) return '已没收'
  if (r.deposit_refunded_fen > 0) return '已退回'
  if (r.deposit_status === 'PAID') return '已付'
  if (r.deposit_status === 'VOIDED') return '已作废'
  return '待付'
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
