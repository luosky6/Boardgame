import type { components } from '@boardgame/api-client'
import { call } from '@/services/api'

export type Order = components['schemas']['OrderOut']
export type OrderBrief = components['schemas']['OrderBrief']
export type UserDebts = components['schemas']['UserDebtsOut']
export type PayOrder = components['schemas']['PayOrderOut']
export type PayInit = components['schemas']['PayInitOut']
export type PaymentStatus = components['schemas']['PaymentStatusOut']
export type AdjustKind = 'DISCOUNT' | 'ROUND_OFF' | 'WAIVE'

const API = '/api/v1/txn'

export const txn = {
  // 店员
  order: (id: string) => call<Order>(`${API}/orders/${id}`),
  offline: (id: string, channel: 'CASH' | 'OTHER_OFFLINE', amountFen: number) =>
    call<Order>(`${API}/orders/${id}/offline-payments`, { method: 'POST', body: { channel, amount_fen: amountFen } }),
  adjust: (id: string, body: { kind: AdjustKind; rate_pct?: number; amount_fen?: number; reason: string }) =>
    call<Order>(`${API}/orders/${id}/adjust`, { method: 'POST', body }),
  lookupDebts: (text: string) => call<UserDebts>(`${API}/debts/lookup`, { method: 'POST', body: { text } }),
  // 顾客
  myDebts: () => call<UserDebts>(`${API}/me/debts`),
  payView: (code: string) => call<PayOrder>(`${API}/pay/${encodeURIComponent(code)}`),
  payWechat: (code: string) => call<PayInit>(`${API}/pay/${encodeURIComponent(code)}/wechat`, { method: 'POST' }),
  payment: (id: string) => call<PaymentStatus>(`${API}/payments/${id}`)
}

export const ORDER_STATUS: Record<string, string> = {
  QUOTED: '待支付',
  OUTSTANDING: '欠款待补缴',
  PAID: '已付清',
  VOIDED: '已作废',
  WRITTEN_OFF: '已登记坏账'
}
