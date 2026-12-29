import type { components } from '@boardgame/api-client'
import { call } from '@/services/api'

export type MatchOptions = components['schemas']['MatchOptions']
export type MyMatches = components['schemas']['MyMatches']
export type Match = components['schemas']['MatchOut']
export type MatchIn = components['schemas']['MatchIn']
export type Play = components['schemas']['PlayOut']
export type MatchResult = Match['my_result']

const API = '/api/v1/gam/me'

/** S13c：对局记录（GAM-10），顾客自愿填写，仅作参考，不进经营指标。 */
export const matches = {
  options: () => call<MatchOptions>(`${API}/match-options`),
  mine: () => call<MyMatches>(`${API}/matches`),
  /** 玩过的桌游（S35 §4.4） */
  plays: () => call<Play[]>(`${API}/plays`),
  /** 结算照片（S35 §4.5）：只有记录人能看 */
  photo: (id: string) => call<{ data_url: string }>(`${API}/matches/${id}/photo`),
  putPhoto: (id: string, data_url: string) => call<void>(`${API}/matches/${id}/photo`, { method: 'PUT', body: { data_url } }),
  dropPhoto: (id: string) => call<void>(`${API}/matches/${id}/photo`, { method: 'DELETE' }),
  record: (body: MatchIn) => call<Match>(`${API}/matches`, { method: 'POST', body }),
  setMine: (id: string, body: { result: MatchResult; score: number | null }) =>
    call<Match>(`${API}/matches/${id}/me`, { method: 'PUT', body }),
  leave: (id: string) => call<void>(`${API}/matches/${id}/me`, { method: 'DELETE' })
}
