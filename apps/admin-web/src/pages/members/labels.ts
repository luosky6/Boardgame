/** S13b 分群文字（口径见 docs/domain/membership-rules.md「生命周期与分群」） */
export const STAGE: Record<string, string> = {
  NEVER: '未到店',
  NEW: '新客',
  ACTIVE: '活跃',
  DORMANT: '沉睡',
  LOST: '流失'
}
export const SEGMENT: Record<string, string> = {
  VALUE: '重要价值',
  RETAIN: '重要挽留',
  POTENTIAL: '潜力',
  GENERAL: '一般',
  NONE: '未到店'
}
export const MEMBER_FILTER: Record<string, string> = { ALL: '全部', MEMBER: '只会员', NON_MEMBER: '只非会员' }
