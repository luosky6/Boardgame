import type { components } from '@boardgame/api-client'
import { call } from '@/services/api'

export type PersonalStats = components['schemas']['PersonalStats']
export type ReportBrief = components['schemas']['ReportBrief']
export type Report = components['schemas']['ReportOut']

const API = '/api/v1/dat'

/** 个人数据（DAT-11，S9b）：只用登录身份，只能看自己的。 */
export const dat = {
  myStats: () => call<PersonalStats>(`${API}/me/stats`),
  myReports: () => call<ReportBrief[]>(`${API}/me/reports`),
  myReport: (period: string) => call<Report>(`${API}/me/reports/${encodeURIComponent(period)}`)
}

export const WEEKDAY = ['周一', '周二', '周三', '周四', '周五', '周六', '周日']
export const SLOT_TEXT: Record<string, string> = { MORNING: '上午', AFTERNOON: '下午', EVENING: '晚上', NIGHT: '深夜' }

/** 分钟 → "12.5 小时" */
export function hoursText(minutes: number): string {
  const h = Math.round((minutes / 60) * 10) / 10
  return `${h} 小时`
}

/** 报告周期的显示：2026-12 → 2026 年 12 月；2026 → 2026 年 */
export function periodText(period: string): string {
  const [y, m] = period.split('-')
  return m ? `${y} 年 ${Number(m)} 月` : `${y} 年`
}
