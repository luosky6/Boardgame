import type { components } from '@boardgame/api-client'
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
  arrivals: () => call<Arrivals>(`${API}/arrivals`)
}

export const PARTY_STATUS: Record<Party['status'], string> = {
  OPEN: '招募中',
  CONFIRMED: '已成团',
  CANCELLED: '已取消',
  COMPLETED: '已结束'
}

export const EXPERIENCE: Record<Party['experience'], string> = {
  ANY: '经验不限',
  PLAYED: '需玩过',
  EXPERT: '需熟练'
}

export const PARTY_ACTIVE = (p: Party) => p.status === 'OPEN' || p.status === 'CONFIRMED'

/** 拼团人数文字：已加入 / 最少~最多 */
export const partySize = (p: Party) => `${p.member_count} 人已加入 · ${p.min_size}~${p.max_size} 人${p.full ? ' · 已满' : ''}`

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
