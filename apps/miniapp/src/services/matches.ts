import type { components } from '@boardgame/api-client'
import { N_ } from '@boardgame/i18n'
import { call } from '@/services/api'

export type MatchOptions = components['schemas']['MatchOptions']
export type MyMatches = components['schemas']['MyMatches']
export type Match = components['schemas']['MatchOut']
export type MatchIn = components['schemas']['MatchIn']
export type MatchResult = Match['my_result']

const API = '/api/v1/gam/me'

export const RESULT: Record<MatchResult, string> = { WIN: N_('胜'), LOSE: N_('负'), DRAW: N_('平'), NONE: N_('不记') }

/** S13c：对局记录（GAM-10），顾客自愿填写，仅作参考，不进经营指标。 */
export const matches = {
  options: () => call<MatchOptions>(`${API}/match-options`),
  mine: () => call<MyMatches>(`${API}/matches`),
  record: (body: MatchIn) => call<Match>(`${API}/matches`, { method: 'POST', body }),
  setMine: (id: string, body: { result: MatchResult; score: number | null }) =>
    call<Match>(`${API}/matches/${id}/me`, { method: 'PUT', body }),
  leave: (id: string) => call<void>(`${API}/matches/${id}/me`, { method: 'DELETE' })
}
