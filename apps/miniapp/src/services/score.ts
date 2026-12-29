import { nav, storage } from '@/adapters'
import { ROUTES } from '@/routes'
import { call } from '@/services/api'
import type { components } from '@boardgame/api-client'
import { alive, type Draft, type Kept, type ScoreInput, type ScoreResult, type SheetOut } from '@/services/scoreSheet'

const API = '/api/v1/rul/sheets'
export type ScoreMatchIn = components['schemas']['ScoreMatchIn']

/** 结算分数（S35）：只提交填写的数量，得分和名次由后端算 */
export const score = {
  sheet: (editionId: string, tableId?: string) => call<SheetOut>(`${API}/${editionId}${tableId ? `?table_id=${tableId}` : ''}`),
  calculate: (sheetId: string, input: ScoreInput) => call<ScoreResult>(`${API}/${sheetId}/score`, { method: 'POST', body: input, idempotent: false }),
  save: (sheetId: string, body: ScoreMatchIn, idempotencyKey: string) =>
    call<components['schemas']['MatchOut']>(`${API}/${sheetId}/match`, { method: 'POST', body, idempotencyKey })
}

export const openScore = (editionId: string, staff = false, tableId?: string) =>
  nav.to(`${staff ? ROUTES.staff.S19Score : ROUTES.customer.C24Score}?edition_id=${editionId}${tableId ? `&table_id=${tableId}` : ''}`)

/** 填到一半的内容只存在本机 */
const KEY = 'rules.score'
const load = () => alive(storage.get<Kept>(KEY) || {}, Date.now())

export const keptScore = {
  get: (key: string): Draft | undefined => load()[key],
  set: (key: string, d: Draft) => storage.set<Kept>(KEY, { ...load(), [key]: { ...d, on: Date.now() } }),
  clear: (key: string) => {
    const all = load()
    delete all[key]
    storage.set<Kept>(KEY, all)
  }
}
