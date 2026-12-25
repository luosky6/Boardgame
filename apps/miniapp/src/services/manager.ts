import type { components } from '@boardgame/api-client'
import { call } from './api'

/** 店长模式（S20）用到的后台接口：只读为主，新增作品走原接口 */
export type Live = components['schemas']['Live']
export type Overview = components['schemas']['Overview']
export type TitleDraft = components['schemas']['TitleDraft']
export type TitleBrief = components['schemas']['TitleBrief']

export const manager = {
  live: () => call<Live>('/api/v1/dat/overview/live'),
  overview: (day: string) => call<Overview>(`/api/v1/dat/overview?start=${day}&end=${day}`),
  titles: (q: string) => call<TitleBrief[]>(`/api/v1/gam/titles?include_catalog=true${q ? `&q=${encodeURIComponent(q)}` : ''}`),
  draft: (link: string) => call<TitleDraft>('/api/v1/gam/titles/draft-from-gstone', { method: 'POST', body: { link }, idempotent: false }),
  /** 按用户编号查会员面板（与后台同一接口）；扫到的会员码走 mbr.lookup */
  member: (userCode: string) => call<components['schemas']['MemberPanel']>(`/api/v1/mbr/admin/users/${encodeURIComponent(userCode)}`),
  createTitle: (body: Record<string, unknown>) => call<{ id: string; code: string }>('/api/v1/gam/titles', { method: 'POST', body })
}
