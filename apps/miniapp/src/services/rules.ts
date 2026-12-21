import { t } from '@boardgame/i18n'
import type { components } from '@boardgame/api-client'
import { storage } from '@/adapters'
import { call } from '@/services/api'

export type RuleGames = components['schemas']['RuleGames']
export type RuleGame = components['schemas']['RuleGame']
export type RuleMessage = components['schemas']['RuleMessageOut']
export type RuleEntry = components['schemas']['RuleEntry']
export type FeedbackReason = NonNullable<RuleMessage['feedback_reason']>
export type RuleChat = components['schemas']['RuleChatOut']

const API = '/api/v1/rul'

/** 桌游助手（S24a）。规则只读，不碰入桌、计费和结账。 */
export const rules = {
  games: (tableId?: string) => call<RuleGames>(`${API}/games${tableId ? `?table_id=${tableId}` : ''}`),
  ask: (editionId: string, question: string, sessionId?: string) =>
    call<RuleMessage>(`${API}/ask`, { method: 'POST', body: { edition_id: editionId, question, session_id: sessionId ?? null } }),
  chat: (id: string) => call<RuleChat>(`${API}/sessions/${id}`),
  feedback: (id: string, helpful: boolean, reason?: FeedbackReason) =>
    call<RuleMessage>(`${API}/messages/${id}/feedback`, { method: 'POST', body: { helpful, reason: reason ?? null } }),
  /** 这条回答依据的规则条目原文 */
  entries: (id: string) => call<RuleEntry[]>(`${API}/messages/${id}/entries`)
}

const DEFAULT_NAME = '桌游助手' // i18n-exempt 与后端默认值一致，用来判断店长有没有改名

/** 店长自定义的名字按原样显示；没改过的默认名跟随界面语言 */
export const assistantName = (name?: string) => (!name || name === DEFAULT_NAME ? t('桌游助手') : name)

/** 本机给每款桌游各记一次对话，离开页面或换桌游再回来能接着看；过了 6 小时当作新的一次 */
const KEY = 'rules.chats'
const CHAT_TTL_MS = 6 * 3600 * 1000
type Kept = Record<string, { session: string; at: number }>

const load = (): Kept =>
  Object.fromEntries(Object.entries(storage.get<Kept>(KEY) || {}).filter(([, k]) => Date.now() - k.at < CHAT_TTL_MS))

export const keptChat = {
  get: (edition: string): string | undefined => load()[edition]?.session,
  /** 最近在问的桌游：桌上没有登记桌游时接着用它 */
  edition: (): string | undefined => Object.entries(load()).sort(([, a], [, b]) => b.at - a.at)[0]?.[0],
  set: (edition: string, session: string) => storage.set<Kept>(KEY, { ...load(), [edition]: { session, at: Date.now() } }),
  clear: (edition: string) => {
    const all = load()
    delete all[edition]
    storage.set<Kept>(KEY, all)
  }
}
