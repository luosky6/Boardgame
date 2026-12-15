import type { Tone } from '../../components/Detail'
/** M-08 各页共用的显示名 */
// 枚举中文名在 @boardgame/labels 统一定义（两端一致）；颜色只属于后台，留在这里
export { PAY_CHANNEL as CHANNEL, ORDER_STATUS as STATUS, ORDER_SOURCE as SOURCE, REFUND_STATUS } from '@boardgame/labels'

/** 订单状态颜色（详情抽屉用） */
export const STATUS_TONE: Record<string, Tone> = { QUOTED: 'orange', OUTSTANDING: 'red', PAID: 'green', VOIDED: 'gray', WRITTEN_OFF: 'gray' }
