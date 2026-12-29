import { nav, storage } from '@/adapters'
import { ROUTES } from '@/routes'
import { call } from '@/services/api'
import type { components } from '@boardgame/api-client'
import { alive, keyOf, latest, type Draft, type Kept, type ScoreInput, type ScoreResult, type SheetOut } from '@/services/scoreSheet'

const API = '/api/v1/rul/sheets'
export type ScoreMatchIn = components['schemas']['ScoreMatchIn']

/** 结算分数（S35）：只提交填写的数量，得分和名次由后端算 */
export const score = {
  /** visit：给哪次到店登分，用当时的玩家编号；不给就是现在这次 */
  sheet: (editionId: string, tableId?: string, visit?: string) => call<SheetOut>(`${API}/${editionId}${tableId ? `?table_id=${tableId}` : visit ? `?seat_id=${visit}` : ''}`),
  /** 哪些桌游版本可以算分，不要求在桌 */
  mine: () => call<string[]>('/api/v1/rul/me/sheets'),
  calculate: (sheetId: string, input: ScoreInput, visit?: string | null) => call<ScoreResult>(`${API}/${sheetId}/score${visit ? `?seat_id=${visit}` : ''}`, { method: 'POST', body: input, idempotent: false }),
  save: (sheetId: string, body: ScoreMatchIn, idempotencyKey: string) =>
    call<components['schemas']['MatchOut']>(`${API}/${sheetId}/match`, { method: 'POST', body, idempotencyKey })
}

export const openScore = (editionId: string, staff = false, tableId?: string) =>
  nav.to(`${staff ? ROUTES.staff.S19Score : ROUTES.customer.C24Score}?edition_id=${editionId}${tableId ? `&table_id=${tableId}` : ''}`)

/** 从"玩过的桌游"给那次到店登分 */
export const openPlayed = (editionId: string, visit: string) => nav.to(`${ROUTES.customer.C24Score}?edition_id=${editionId}&visit=${visit}`)

/** 填到一半的内容只存在本机 */
const KEY = 'rules.score'
const load = () => alive(storage.get<Kept>(KEY) || {}, Date.now())

export const keptScore = {
  get: (keep: string, visit?: string | null): Draft | undefined => load()[keyOf(keep, visit)],
  latest: (keep: string, visit?: string) => latest(load(), keep, Date.now(), visit),
  set: (keep: string, d: Draft) => storage.set<Kept>(KEY, { ...load(), [keyOf(keep, d.sheet.seat_id)]: { ...d, on: Date.now() } }),
  clear: (keep: string, visit?: string | null) => {
    const all = load()
    delete all[keyOf(keep, visit)]
    storage.set<Kept>(KEY, all)
  }
}
