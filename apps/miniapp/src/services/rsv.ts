import type { components } from '@boardgame/api-client'
import { t } from '@boardgame/i18n'
import { call } from '@/services/api'

export type Reservation = components['schemas']['ReservationOut']
export type RsvSettings = components['schemas']['RsvSettings']
export type ReservationIn = components['schemas']['ReservationIn']
export type StaffReservationIn = components['schemas']['StaffReservationIn']
export type ReservationUpdate = components['schemas']['ReservationUpdate']
export type Party = components['schemas']['PartyOut']
export type PartyIn = components['schemas']['PartyIn']
export type Arrivals = components['schemas']['Arrivals']

const API = '/api/v1/rsv'

export { RSV_STATUS, PARTY_STATUS, PARTY_EXPERIENCE as EXPERIENCE } from '@boardgame/labels'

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
  arrivals: () => call<Arrivals>(`${API}/arrivals`)
}

export const PARTY_ACTIVE = (p: Party) => p.status === 'OPEN' || p.status === 'CONFIRMED'

/** 拼团人数文字：已加入 / 最少~最多 */
export const partySize = (p: Party) => `${t('{{n}} 人已加入 · {{min}}~{{max}} 人', { n: p.member_count, min: p.min_size, max: p.max_size })}${p.full ? ` · ${t('已满')}` : ''}`

export interface LobbyFilter {
  day?: string
  title_id?: string
  beginner_friendly?: boolean
  has_spots?: boolean
}

export const party = {
  create: (body: PartyIn) => call<Party>(`${API}/parties`, { method: 'POST', body }),
  lobby: (f: LobbyFilter = {}) => {
    const q = Object.entries(f)
      .filter(([, v]) => v !== undefined && v !== false && v !== '')
      .map(([k, v]) => `${k}=${encodeURIComponent(String(v))}`)
      .join('&')
    return call<Party[]>(`${API}/parties${q ? `?${q}` : ''}`)
  },
  mine: () => call<Party[]>(`${API}/me/parties`),
  get: (id: string) => call<Party>(`${API}/parties/${id}`),
  join: (id: string) => call<Party>(`${API}/parties/${id}/join`, { method: 'POST' }),
  leave: (id: string) => call<Party>(`${API}/parties/${id}/leave`, { method: 'POST' }),
  cancel: (id: string, reason?: string) =>
    call<Party>(`${API}/parties/${id}/cancel`, { method: 'POST', body: { reason: reason || null } }),
  byDay: (day: string) => call<Party[]>(`${API}/staff/parties?day=${day}`)
}

/** 修改时只提交变了的时间字段（时间没变时不重新校验"已过开始时间"） */
export function timeChange(r: Reservation, v: { start_at: string; minutes: number }): { start_at?: string; minutes?: number } {
  const out: { start_at?: string; minutes?: number } = {}
  if (Date.parse(v.start_at) !== Date.parse(r.start_at)) out.start_at = v.start_at
  if (v.minutes !== r.minutes) out.minutes = v.minutes
  return out
}
