/**
 * 枚举值 → 中文名。小程序和后台都从这里取，不在页面里各写一份（同一个状态两端叫法必须一致）。
 *
 * - 措辞以术语表（docs/domain/glossary.md）和状态机（docs/domain/state-machines.md）为准；
 * - 有 OpenAPI 枚举的组，test/labels.test.mjs 校验键和后端枚举完全一致；
 *   订单状态、订单来源、支付渠道、退款状态在接口里是普通字符串，取值对照 backend/app/txn/models.py；
 * - 颜色、图标等展示细节属于各端自己，不放在这里；页面标题这类文案（如"补缴欠款"）也不放这里。
 */

export type Labels = Readonly<Record<string, string>>

/** 取中文名；没有登记的值原样显示（不让页面出现空白） */
export function label(map: Labels, value: string | null | undefined): string {
  if (value == null) return ''
  return map[value] ?? value
}

// ---------- 交易（TXN） ----------

/** 订单状态（state-machines §6） */
export const ORDER_STATUS: Labels = {
  QUOTED: '待支付',
  OUTSTANDING: '欠款',
  PAID: '已付清',
  VOIDED: '已作废',
  WRITTEN_OFF: '坏账'
}

/** 订单来源 */
export const ORDER_SOURCE: Labels = {
  CHECKOUT: '结账',
  SEAT_DEBT: '代结账欠款',
  WRITE_OFF: '登记坏账',
  MEMBERSHIP: '会员卡',
  TOPUP: '储值充值',
  PRODUCT: '点单',
  RSV_DEPOSIT: '预约押金',
  RENTAL_DEPOSIT: '租借押金',
  RENTAL_FEE: '租借费用'
}

/** 支付渠道 */
export const PAY_CHANNEL: Labels = {
  WECHAT: '微信支付',
  CASH: '现金',
  OTHER_OFFLINE: '店内收款码 / 其他',
  WALLET: '储值',
  VOUCHER: '团购券'
}

/** 退款状态 */
export const REFUND_STATUS: Labels = { PENDING: '处理中', SUCCEEDED: '成功', FAILED: '失败' }

// ---------- 运营（OPS） ----------

/** 服务工单类型 */
export const TICKET_TYPE: Labels = {
  CALL: '呼叫店员',
  CHECKOUT_HELP: '结账协助',
  ORDER: '点单',
  TEACH: '教学',
  RULES: '规则讲解',
  CLEAN: '清理',
  RESHELVE: '归位',
  REPAIR: '维修',
  OTHER: '其他'
}

/** 服务工单状态 */
export const TICKET_STATUS: Labels = { OPEN: '待处理', IN_PROGRESS: '处理中', DONE: '已完成', CANCELLED: '已取消' }

/** 异常类型 */
export const EXCEPTION_TYPE: Labels = {
  DEBT: '欠款',
  BAD_DEBT: '坏账',
  OVERTIME_SEAT: '超时未结账',
  PAYMENT_MISMATCH: '支付金额不符',
  PAID_ON_VOID: '作废后到账',
  RENTAL_OVERDUE: '租借逾期',
  DEVICE_OFFLINE: '设备离线'
}

/** 检查清单类型 */
export const CHECKLIST_KIND: Labels = { OPEN: '开店', DAILY: '日常', CLOSE: '闭店' }

/** 未满足需求登记的类型 */
export const UNMET_KIND: Labels = { TABLE_FULL: '满桌被拒', GAME_UNAVAILABLE: '想玩的桌游没有', OTHER: '其他' }

// ---------- 桌游资产（GAM） ----------

/** 作品到店状态（S16） */
export const ARRIVAL: Labels = { ARRIVED: '已到店', CROWDFUNDING: '众筹中', IN_TRANSIT: '在路上' }

/** 租借状态 */
export const RENTAL_STATUS: Labels = {
  PENDING: '待付押金',
  ACTIVE: '租借中',
  OVERDUE: '已逾期',
  RETURNED: '已归还',
  CANCELLED: '已取消',
  LOST: '已丢失'
}

/** 配件状况：租借归还验收、配件检查结果共用 */
export const COMPONENT_CONDITION: Labels = { OK: '完好', MISSING: '缺件', DAMAGED: '损坏' }

/** 配件检查的发起原因 */
export const INSPECT_REASON: Labels = { USAGE: '使用次数到了', AGE: '间隔天数到了', MANUAL: '手动发起' }

// ---------- 预约（RSV） ----------

/** 预约状态 */
export const RSV_STATUS: Labels = {
  PENDING: '待付押金',
  CONFIRMED: '已确认',
  CANCELLED: '已取消',
  ARRIVED: '已到店',
  NO_SHOW: '爽约'
}

/** 拼团状态 */
export const PARTY_STATUS: Labels = { OPEN: '招募中', CONFIRMED: '已成团', CANCELLED: '已取消', COMPLETED: '已结束' }

/** 拼团的经验要求 */
export const PARTY_EXPERIENCE: Labels = { ANY: '经验不限', PLAYED: '需玩过', EXPERT: '需熟练' }

/** 会员生命周期阶段（S13b，口径见 docs/domain/membership-rules.md「生命周期与分群」） */
export const MEMBER_STAGE: Labels = { NEVER: '未到店', NEW: '新客', ACTIVE: '活跃', DORMANT: '沉睡', LOST: '流失' }

/** 会员价值分组（S13b） */
export const MEMBER_SEGMENT: Labels = { VALUE: '重要价值', RETAIN: '重要挽留', POTENTIAL: '潜力', GENERAL: '一般', NONE: '未到店' }

/** 自动化规则的会员范围（S13b） */
export const MEMBER_FILTER: Labels = { ALL: '全部', MEMBER: '只会员', NON_MEMBER: '只非会员' }
