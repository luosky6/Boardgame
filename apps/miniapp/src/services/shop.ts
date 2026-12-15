import type { components } from '@boardgame/api-client'
import { t } from '@boardgame/i18n'
import { call } from '@/services/api'
import type { Order } from '@/services/txn'

export type Catalog = components['schemas']['CatalogOut']
export type Charge = components['schemas']['ChargeOut']
export type ProductOrderResult = components['schemas']['ProductOrderOut']
export type VoucherType = components['schemas']['VoucherTypeOut']
export type RefundOptions = components['schemas']['RefundOptionsOut']

/** 点单、团购券、退款（S5c） */
export const shop = {
  catalog: () => call<Catalog>('/api/v1/txn/catalog'),
  /** 顾客给自己点（不带 seatId）；店员替玩家点（带 seatId） */
  placeOrder: (items: Array<{ product_id: string; qty: number }>, seatId?: string) =>
    call<ProductOrderResult>('/api/v1/ses/product-orders', {
      method: 'POST',
      body: { items, seat_id: seatId ?? null }
    }),
  myCharges: () => call<Charge[]>('/api/v1/ses/me/charges'),
  seatCharges: (seatId: string) => call<Charge[]>(`/api/v1/ses/seats/${seatId}/charges`),
  cancelCharge: (id: string, reason: string) =>
    call<Charge>(`/api/v1/txn/charges/${id}/cancel`, { method: 'POST', body: { reason } }),
  voucherTypes: () => call<VoucherType[]>('/api/v1/txn/voucher-types'),
  redeemVoucher: (orderId: string, body: { voucher_type_id: string; code: string; seat_id?: string | null }) =>
    call<Order>(`/api/v1/txn/orders/${orderId}/vouchers`, { method: 'POST', body }),
  refundOptions: (orderId: string) => call<RefundOptions>(`/api/v1/txn/orders/${orderId}/refund-options`),
  refund: (orderId: string, body: { payment_id: string; amount_fen: number; reason: string }) =>
    call<Order>(`/api/v1/txn/orders/${orderId}/refunds`, { method: 'POST', body })
}

export { PAY_CHANNEL as CHANNEL_TEXT } from '@boardgame/labels'

export function voucherText(v: VoucherType, yuan: (fen: number) => string): string {
  const what = v.kind === 'HOURS' ? t('抵 {{h}} 小时', { h: v.hours }) : t('抵 {{amount}}', { amount: yuan(v.face_fen ?? 0) })
  return `${v.platform} · ${t('{{title}}（{{n}}）', { title: v.name, n: what })}`
}
