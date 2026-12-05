import type { components } from '@boardgame/api-client'

export type TitleBrief = components['schemas']['TitleBrief']
export type TitleDetail = components['schemas']['TitleDetail']
export type Term = components['schemas']['TermOut']
export type CopyOut = components['schemas']['CopyOut']
export type CopyDetail = components['schemas']['CopyDetail']
export type CopyPublic = components['schemas']['CopyPublic']
export type CopyStatus = CopyOut['status']

export const COPY_STATUS: Record<CopyStatus, string> = {
  ON_SHELF: '在架',
  INSPECTION: '检查中',
  MAINTENANCE: '维修中',
  RETIRED: '已退役'
}

/** 店员端可以做的状态变更（退役只在后台做，需要 gam.catalog.manage）——与后端状态机一致，最终以后端校验为准 */
export const STAFF_TRANSITIONS: Record<CopyStatus, { to: CopyStatus; label: string }[]> = {
  ON_SHELF: [
    { to: 'INSPECTION', label: '送检' },
    { to: 'MAINTENANCE', label: '送修' }
  ],
  INSPECTION: [
    { to: 'ON_SHELF', label: '上架' },
    { to: 'MAINTENANCE', label: '送修' }
  ],
  MAINTENANCE: [{ to: 'ON_SHELF', label: '上架' }],
  RETIRED: []
}

export const players = (t: { min_players: number; max_players: number }) =>
  t.min_players === t.max_players ? `${t.min_players} 人` : `${t.min_players}~${t.max_players} 人`

export const stars = (n: number) => '★'.repeat(n) + '☆'.repeat(5 - n)

/** 拼查询串：数组参数重复写 key（FastAPI 的列表参数格式） */
export function query(params: Record<string, string | number | string[] | undefined>): string {
  const parts: string[] = []
  for (const [k, v] of Object.entries(params)) {
    if (v === undefined || v === '') continue
    for (const item of Array.isArray(v) ? v : [v]) parts.push(`${k}=${encodeURIComponent(String(item))}`)
  }
  return parts.length ? `?${parts.join('&')}` : ''
}
