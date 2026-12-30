import type { components } from '@boardgame/api-client'
import { t } from '@boardgame/i18n'
import { call } from '@/services/api'
import type { Order } from '@/services/txn'

export type Catalog = components['schemas']['CatalogOut']
export type Charge = components['schemas']['ChargeOut']
export type ProductOrderResult = components['schemas']['ProductOrderOut']
export type VoucherType = components['schemas']['VoucherTypeOut']
export interface VoucherBody {
  voucher_type_id: string
  code: string
  seat_id?: string | null
}
export interface RefundBody {
  payment_id: string
  amount_fen: number
  reason: string
  /** 储值付款人已注销：钱实际怎么退的（S42） */
  offline_channel?: 'CASH' | 'OTHER_OFFLINE'
  /** 打开退款时看到的多收金额，后端核对有没有变（S51） */
  expected_excess_fen?: number
}
export type RefundOptions = components['schemas']['RefundOptionsOut']

/** 点单、团购券、退款（S5c） */
export const shop = {
  catalog: () => call<Catalog>('/api/v1/txn/catalog'),
  /** 顾客给自己点（不带 seatId）；店员替玩家点（带 seatId） */
  placeOrder: (items: Array<{ product_id: string; qty: number }>, seatId: string | undefined, idempotencyKey: string) =>
    call<ProductOrderResult>('/api/v1/ses/product-orders', {
      method: 'POST',
      body: { items, seat_id: seatId ?? null },
      idempotencyKey
    }),
  myCharges: () => call<Charge[]>('/api/v1/ses/me/charges'),
  seatCharges: (seatId: string) => call<Charge[]>(`/api/v1/ses/seats/${seatId}/charges`),
  cancelCharge: (id: string, reason: string) =>
    call<Charge>(`/api/v1/txn/charges/${id}/cancel`, { method: 'POST', body: { reason } }),
  voucherTypes: () => call<VoucherType[]>('/api/v1/txn/voucher-types'),
  redeemVoucher: (orderId: string, body: VoucherBody, idempotencyKey: string) =>
    call<Order>(`/api/v1/txn/orders/${orderId}/vouchers`, { method: 'POST', body, idempotencyKey }),
  refundOptions: (orderId: string) => call<RefundOptions>(`/api/v1/txn/orders/${orderId}/refund-options`),
  refund: (orderId: string, body: RefundBody, idempotencyKey: string) =>
    call<Order>(`/api/v1/txn/orders/${orderId}/refunds`, { method: 'POST', body, idempotencyKey })
}

export function voucherText(v: VoucherType, yuan: (fen: number) => string): string {
  const what = v.kind === 'HOURS' ? t('抵 {{h}} 小时', { h: v.hours }) : t('抵 {{amount}}', { amount: yuan(v.face_fen ?? 0) })
  return `${v.platform} · ${t('{{title}}（{{n}}）', { title: v.name, n: what })}`
}
