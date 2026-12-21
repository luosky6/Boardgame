import type { components } from '@boardgame/api-client'
import { storage } from '@/adapters'
import { call } from '@/services/api'
import { seatMark } from '@/services/timer'

export type Board = components['schemas']['BoardOut']
export type BoardTable = components['schemas']['BoardTable']
export type BoardSeat = components['schemas']['BoardSeat']
export type Session = components['schemas']['SessionOut']
export type Seat = components['schemas']['SeatOut']
export type MoveOut = components['schemas']['MoveOut']
export type TableEntry = components['schemas']['TableEntryOut']
export type MySeat = components['schemas']['MySeatOut']
export type Checkout = components['schemas']['CheckoutOut']
export type CheckoutBrief = components['schemas']['CheckoutBrief']
export interface EndOverride {
  seat_id: string
  ended_at: string
  reason: string
}

const API = '/api/v1/ses'

export const ses = {
  // 顾客
  entry: (token: string) => call<TableEntry>(`${API}/tables/${encodeURIComponent(token)}`),
  bindSelf: (token: string, seatId: string) =>
    call<MySeat>(`${API}/tables/${encodeURIComponent(token)}/bind`, { method: 'POST', body: { seat_id: seatId } }),
  /** quiet：不需要登录的页面用，登录失效时不跳登录页 */
  myCurrent: (quiet = false) => call<MySeat | null>(`${API}/me/current`, { quiet401: quiet }),
  // 店员
  board: () => call<Board>(`${API}/board`),
  session: (id: string) => call<Session>(`${API}/sessions/${id}`),
  /** reservationId / partyId：关联今天的预约或已成团的拼团（二选一）；confirmHeld：桌位被别的预约预留时确认仍登记（S7a、S7b） */
  register: (
    tableId: string,
    count: number,
    identityCodes: string[],
    opts: { reservationId?: string; partyId?: string; confirmHeld?: boolean } = {}
  ) =>
    call<Session>(`${API}/tables/${tableId}/players`, {
      method: 'POST',
      body: {
        count,
        identity_codes: identityCodes,
        reservation_id: opts.reservationId ?? null,
        party_id: opts.partyId ?? null,
        confirm_held: !!opts.confirmHeld
      }
    }),
  bind: (seatId: string, identityCode: string) =>
    call<Session>(`${API}/seats/${seatId}/bind`, { method: 'POST', body: { identity_code: identityCode } }),
  unbind: (seatId: string, reason: string) =>
    call<Session>(`${API}/seats/${seatId}/unbind`, { method: 'POST', body: { reason } }),
  swap: (a: string, b: string, reason: string) =>
    call<Session>(`${API}/seats/swap-binding`, { method: 'POST', body: { seat_a: a, seat_b: b, reason } }),
  note: (seatId: string, note: string) => call<Session>(`${API}/seats/${seatId}/note`, { method: 'PUT', body: { note } }),
  remove: (seatIds: string[], reason: string) =>
    call<Session[]>(`${API}/seats/remove`, { method: 'POST', body: { seat_ids: seatIds, reason } }),
  correctStart: (seatIds: string[], startedAt: string, reason: string) =>
    call<Session[]>(`${API}/seats/correct-start`, {
      method: 'POST',
      body: { seat_ids: seatIds, started_at: startedAt, reason }
    }),
  move: (seatIds: string[], targetTableId: string) =>
    call<MoveOut>(`${API}/seats/move`, { method: 'POST', body: { seat_ids: seatIds, target_table_id: targetTableId } }),
  // 结账（S5a）
  startCheckout: (seatIds: string[], endOverrides: EndOverride[] = [], payerText?: string) =>
    call<Checkout>(`${API}/checkouts`, {
      method: 'POST',
      body: { seat_ids: seatIds, end_overrides: endOverrides, payer_text: payerText ?? null }
    }),
  checkouts: () => call<CheckoutBrief[]>(`${API}/checkouts`),
  checkout: (id: string) => call<Checkout>(`${API}/checkouts/${id}`),
  cancelCheckout: (id: string) => call<Checkout>(`${API}/checkouts/${id}/cancel`, { method: 'POST' }),
  renewQuote: (id: string) => call<Checkout>(`${API}/checkouts/${id}/renew`, { method: 'POST' }),
  debt: (seatIds: string[], reason: string, endedAt?: string) =>
    call<Session[]>(`${API}/seats/debt`, { method: 'POST', body: { seat_ids: seatIds, reason, ended_at: endedAt } }),
  writeOff: (seatIds: string[], reason: string, endedAt?: string) =>
    call<Session[]>(`${API}/seats/write-off`, { method: 'POST', body: { seat_ids: seatIds, reason, ended_at: endedAt } })
}

/** "新"标记只存在本机：每个会话记下看过的 "玩家ID:是否绑定" */
const seenKey = (sessionId: string) => `ses.seen.${sessionId}`

export function isNewSeat(sessionId: string, seat: { id: string; bound: boolean }): boolean {
  const seen = storage.get<string[]>(seenKey(sessionId))
  return !seen || !seen.includes(seatMark(seat.id, seat.bound))
}

export function markSeen(sessionId: string, seats: Array<{ id: string; user_id?: string | null }>) {
  storage.set(
    seenKey(sessionId),
    seats.map((s) => seatMark(s.id, !!s.user_id))
  )
}

/** 店员端显示名：会员昵称优先，访客显示编号 */
export const seatName = (s: { label: string; nickname?: string | null }) => s.nickname || s.label
