import { t } from '@boardgame/i18n'
import type { components } from '@boardgame/api-client'
import { nav, storage } from '@/adapters'
import { ROUTES } from '@/routes'
import { call } from '@/services/api'
import type { Learning, LessonPath } from '@/services/lessonFlow'

export type RuleGames = components['schemas']['RuleGames']
export type RuleGame = components['schemas']['RuleGame']
export type RuleMessage = components['schemas']['RuleMessageOut']
export type RuleEntry = components['schemas']['RuleEntry']
export type FeedbackReason = NonNullable<RuleMessage['feedback_reason']>
export type LessonUnit = components['schemas']['LessonUnitOut']
export type LessonQuery = Partial<components['schemas']['LessonPathIn']>
export type RuleLookupOut = components['schemas']['LookupOut']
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
  entries: (id: string) => call<RuleEntry[]>(`${API}/messages/${id}/entries`),
  /** 按名称查讲解、说明和规则书条目（S53）。不调用模型 */
  lookup: (editionId: string, q: LessonQuery & { q: string }) => call<RuleLookupOut>(`${API}/lookup/${editionId}`, { method: 'POST', body: q }),
  /** 适合本桌的讲解目录，不含正文（S31）。没给人数和扩展时按这张桌的登记 */
  lessonPath: (editionId: string, q: LessonQuery) => call<LessonPath>(`${API}/lessons/${editionId}/path`, { method: 'POST', body: q }),
  lessonUnit: (editionId: string, unitId: string, q: LessonQuery) => call<LessonUnit>(`${API}/lessons/${editionId}/units/${unitId}`, { method: 'POST', body: q }),
  /** 看了例子、请了店员：只计次数 */
  lessonEvent: (editionId: string, unitId: string, q: LessonQuery, event: 'EXAMPLE' | 'STAFF') =>
    call<void>(`${API}/lessons/${editionId}/units/${unitId}/events`, { method: 'POST', body: { ...q, event } })
}

/** 在桌游详情里选好的桌游：助手页已经打开时退回去，由它取走 */
export interface RulePick {
  edition: string
  /** 过去后，新对话先问要不要开始初次教学 */
  learn: boolean
}
let picked: RulePick | undefined
export const takeRulePick = () => {
  const p = picked
  picked = undefined
  return p
}
/** 桌游详情 → 桌游助手 */
export const openRules = (pick: RulePick) => {
  picked = pick
  if (nav.backTo(ROUTES.customer.C23Rules)) return
  picked = undefined
  nav.to(`${ROUTES.customer.C23Rules}?edition_id=${pick.edition}${pick.learn ? '&learn=1' : ''}`)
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

/** 初次教学的进度：只记在本机，和对话一样保留 6 小时（S31） */
const LESSON_KEY = 'rules.learning'
type KeptLessons = Record<string, Learning & { on: number }>
const loadLessons = (): KeptLessons =>
  Object.fromEntries(Object.entries(storage.get<KeptLessons>(LESSON_KEY) || {}).filter(([, k]) => k.seen && Date.now() - k.on < CHAT_TTL_MS))

/** 店员可能同时给几桌讲同一款，各桌各记各的 */
export const lessonKey = (edition: string, tableId?: string) => (tableId ? `${edition}@${tableId}` : edition)

export const keptLesson = {
  get: (key: string): Learning | undefined => loadLessons()[key],
  set: (key: string, me: Learning) => storage.set<KeptLessons>(LESSON_KEY, { ...loadLessons(), [key]: { ...me, on: Date.now() } }),
  clear: (key: string) => {
    const all = loadLessons()
    delete all[key]
    storage.set<KeptLessons>(LESSON_KEY, all)
  }
}
