import type { components } from '@boardgame/api-client'
import { call } from '@/services/api'

export type Order = components['schemas']['OrderOut']
export type OrderBrief = components['schemas']['OrderBrief']
export type UserDebts = components['schemas']['UserDebtsOut']
export type PayOrder = components['schemas']['PayOrderOut']
export type Coupon = components['schemas']['CouponOut']
export type PayInit = components['schemas']['PayInitOut']
export type PaymentStatus = components['schemas']['PaymentStatusOut']
export type AdjustKind = 'DISCOUNT' | 'ROUND_OFF' | 'WAIVE'
export type MemberPricing = components['schemas']['MemberPricing']

const API = '/api/v1/txn'

export const txn = {
  // 店员
  order: (id: string) => call<Order>(`${API}/orders/${id}`),
  offline: (id: string, channel: 'CASH' | 'OTHER_OFFLINE', amountFen: number) =>
    call<Order>(`${API}/orders/${id}/offline-payments`, { method: 'POST', body: { channel, amount_fen: amountFen } }),
  adjust: (id: string, body: { kind: AdjustKind; rate_pct?: number; amount_fen?: number; reason: string }) =>
    call<Order>(`${API}/orders/${id}/adjust`, { method: 'POST', body }),
  /** 店员扫顾客动态会员码扣储值 */
  walletPay: (id: string, text: string) =>
    call<Order>(`${API}/orders/${id}/wallet-payments`, { method: 'POST', body: { text } }),
  memberPricing: () => call<MemberPricing>(`${API}/member-pricing`),
  lookupDebts: (text: string) => call<UserDebts>(`${API}/debts/lookup`, { method: 'POST', body: { text } }),
  // 顾客
  myDebts: () => call<UserDebts>(`${API}/me/debts`),
  /** C-13 我的账单：付款人是自己的订单 */
  myOrders: (before?: string) =>
    call<OrderBrief[]>(`${API}/me/orders${before ? `?before=${encodeURIComponent(before)}` : ''}`),
  myOrder: (id: string) => call<Order>(`${API}/me/orders/${id}`),
  payView: (code: string) => call<PayOrder>(`${API}/pay/${encodeURIComponent(code)}`),
  payWechat: (code: string) => call<PayInit>(`${API}/pay/${encodeURIComponent(code)}/wechat`, { method: 'POST' }),
  payCoupon: (code: string, couponId: string | null) =>
    call<PayOrder>(`${API}/pay/${encodeURIComponent(code)}/coupon`, { method: 'POST', body: { coupon_id: couponId } }),
  myCoupons: () => call<Coupon[]>(`${API}/me/coupons`),
  payWallet: (code: string) => call<PayOrder>(`${API}/pay/${encodeURIComponent(code)}/wallet`, { method: 'POST' }),
  payment: (id: string) => call<PaymentStatus>(`${API}/payments/${id}`),
  // 会员卡、充值订单（顾客为自己下单；店员代下时带 userId）
  membershipOrder: (productId: string, userId?: string) =>
    call<Order>(`${API}/membership-orders`, { method: 'POST', body: { product_id: productId, user_id: userId ?? null } }),
  topupOrder: (amountFen: number, userId?: string) =>
    call<Order>(`${API}/topup-orders`, { method: 'POST', body: { amount_fen: amountFen, user_id: userId ?? null } })
}

export const ORDER_STATUS: Record<string, string> = {
  QUOTED: '待支付',
  OUTSTANDING: '欠款待补缴',
  PAID: '已付清',
  VOIDED: '已作废',
  WRITTEN_OFF: '已登记坏账'
}

export const SOURCE_TEXT: Record<string, string> = {
  CHECKOUT: '结账',
  SEAT_DEBT: '欠款',
  WRITE_OFF: '坏账',
  MEMBERSHIP: '会员卡',
  TOPUP: '储值充值',
  PRODUCT: '点单',
  RSV_DEPOSIT: '预约押金'
}
