import type { components } from '@boardgame/api-client'
import { call } from '@/services/api'

export type Reservation = components['schemas']['ReservationOut']
export type RsvSettings = components['schemas']['RsvSettings']
export type ReservationIn = components['schemas']['ReservationIn']
export type StaffReservationIn = components['schemas']['StaffReservationIn']
export type ReservationUpdate = components['schemas']['ReservationUpdate']

const API = '/api/v1/rsv'

export const RSV_STATUS: Record<Reservation['status'], string> = {
  PENDING: '待付押金',
  CONFIRMED: '已确认',
  CANCELLED: '已取消',
  ARRIVED: '已到店',
  NO_SHOW: '爽约'
}

export const ACTIVE = (r: Reservation) => r.status === 'PENDING' || r.status === 'CONFIRMED'

export const rsv = {
  settings: () => call<RsvSettings>(`${API}/settings`),
  // 顾客
  create: (body: ReservationIn) => call<Reservation>(`${API}/reservations`, { method: 'POST', body }),
  mine: () => call<Reservation[]>(`${API}/me/reservations`),
  update: (id: string, body: ReservationUpdate) => call<Reservation>(`${API}/reservations/${id}`, { method: 'PATCH', body }),
  cancel: (id: string, reason?: string) =>
    call<Reservation>(`${API}/reservations/${id}/cancel`, { method: 'POST', body: { reason: reason || null } }),
  // 店员
  staffCreate: (body: StaffReservationIn) => call<Reservation>(`${API}/staff/reservations`, { method: 'POST', body }),
  byDay: (day: string) => call<Reservation[]>(`${API}/reservations?day=${day}`),
  arrivals: () => call<Reservation[]>(`${API}/arrivals`)
}

/** 修改时只提交变了的时间字段（时间没变时不重新校验"已过开始时间"） */
export function timeChange(r: Reservation, v: { start_at: string; minutes: number }): { start_at?: string; minutes?: number } {
  const out: { start_at?: string; minutes?: number } = {}
  if (Date.parse(v.start_at) !== Date.parse(r.start_at)) out.start_at = v.start_at
  if (v.minutes !== r.minutes) out.minutes = v.minutes
  return out
}
