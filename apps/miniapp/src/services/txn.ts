import type { components } from '@boardgame/api-client'
import { call } from '@/services/api'

export type Order = components['schemas']['OrderOut']
export type OrderBrief = components['schemas']['OrderBrief']
export type UserDebts = components['schemas']['UserDebtsOut']
export type PayOrder = components['schemas']['PayOrderOut']
export type Coupon = components['schemas']['CouponOut']
export type PayInit = components['schemas']['PayInitOut']
export type PaymentStatus = components['schemas']['PaymentStatusOut']
export type OfflineBody = components['schemas']['OfflinePaymentIn']
export type AdjustKind = 'DISCOUNT' | 'ROUND_OFF' | 'WAIVE'
export interface AdjustBody {
  kind: AdjustKind
  rate_pct?: number
  amount_fen?: number
  reason: string
}
export type MemberPricing = components['schemas']['MemberPricing']

const API = '/api/v1/txn'

export const txn = {
  // 店员
  order: (id: string) => call<Order>(`${API}/orders/${id}`),
  /** 幂等键由 services/pending 管理，没收到结果时重试要用原来的键（S37） */
  offline: (id: string, body: OfflineBody, idempotencyKey: string) =>
    call<Order>(`${API}/orders/${id}/offline-payments`, { method: 'POST', body, idempotencyKey }),
  adjust: (id: string, body: AdjustBody, idempotencyKey: string) =>
    call<Order>(`${API}/orders/${id}/adjust`, { method: 'POST', body, idempotencyKey }),
  /** 店员扫顾客动态会员码扣储值 */
  walletPay: (id: string, body: components['schemas']['WalletPayIn'], idempotencyKey: string) =>
    call<Order>(`${API}/orders/${id}/wallet-payments`, { method: 'POST', body, idempotencyKey }),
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

