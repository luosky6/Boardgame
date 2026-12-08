import type { Tone } from '../../components/Detail'
/** M-08 各页共用的显示名 */
export const CHANNEL: Record<string, string> = {
  WECHAT: '微信支付',
  CASH: '现金',
  OTHER_OFFLINE: '店内收款码 / 其他',
  WALLET: '储值',
  VOUCHER: '团购券'
}

export const STATUS: Record<string, string> = {
  QUOTED: '待支付',
  OUTSTANDING: '欠款',
  PAID: '已付清',
  VOIDED: '已作废',
  WRITTEN_OFF: '坏账'
}
/** 订单状态颜色（详情抽屉用） */
export const STATUS_TONE: Record<string, Tone> = { QUOTED: 'orange', OUTSTANDING: 'red', PAID: 'green', VOIDED: 'gray', WRITTEN_OFF: 'gray' }
export const SOURCE: Record<string, string> = {
  CHECKOUT: '结账',
  SEAT_DEBT: '代结账欠款',
  WRITE_OFF: '登记坏账',
  MEMBERSHIP: '会员卡',
  TOPUP: '储值充值',
  PRODUCT: '商品（即付）',
  RSV_DEPOSIT: '预约押金'
}
export const REFUND_STATUS: Record<string, string> = { PENDING: '处理中', SUCCEEDED: '成功', FAILED: '失败' }
