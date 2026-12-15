import { N_ } from '@boardgame/i18n'

/** S13b 分群文字（口径见 docs/domain/membership-rules.md「生命周期与分群」） */
export const STAGE: Record<string, string> = {
  NEVER: N_('未到店'),
  NEW: N_('新客'),
  ACTIVE: N_('活跃'),
  DORMANT: N_('沉睡'),
  LOST: N_('流失')
}
export const SEGMENT: Record<string, string> = {
  VALUE: N_('重要价值'),
  RETAIN: N_('重要挽留'),
  POTENTIAL: N_('潜力'),
  GENERAL: N_('一般'),
  NONE: N_('未到店')
}
export const MEMBER_FILTER: Record<string, string> = { ALL: N_('全部'), MEMBER: N_('只会员'), NON_MEMBER: N_('只非会员') }
