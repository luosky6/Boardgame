import { dictLabel } from '@boardgame/labels'
import { t } from '@/i18n'
import { yuan } from '@/services/money'
import type { RefundBody, VoucherBody } from '@/services/shop'
import type { AdjustBody, OfflineBody } from '@/services/txn'

/** 订单上会重复生效的操作；没收到结果时连内容一起记在本机，用原来的键重试（S38） */
export type OrderAct =
  | { act: 'PAY'; data: OfflineBody }
  | { act: 'WALLET'; data: { text: string; expected_fen?: number } }
  | { act: 'VOUCHER'; data: VoucherBody }
  | { act: 'REFUND'; data: RefundBody }
  | { act: 'ADJUST'; data: AdjustBody }

export function actText({ act, data }: OrderAct): string {
  if (act === 'PAY') return `${dictLabel('txn.pay_channel', data.channel)} ${yuan(data.amount_fen)}`
  if (act === 'WALLET') return t('扣储值')
  if (act === 'VOUCHER') return `${t('核销团购券')} ${data.code}`
  if (act === 'REFUND') return `${t('退款')} ${data.offline_channel ? `${dictLabel('txn.pay_channel', data.offline_channel)} ` : ''}${yuan(data.amount_fen)}`
  if (data.kind === 'DISCOUNT') return `${t('打折')} ${data.rate_pct}%`
  return data.kind === 'ROUND_OFF' ? `${t('抹零')} ${yuan(data.amount_fen ?? 0)}` : t('免单')
}
