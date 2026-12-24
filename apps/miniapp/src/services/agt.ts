import type { components } from '@boardgame/api-client'
import { storage } from '@/adapters'
import { call, newIdempotencyKey } from '@/services/api'
import type { Topic } from '@/services/basic'

type S = components['schemas']
export type TurnOut = S['TurnOut']
export type AgentOut = S['AgentOut']
export type AgentCard = S['Card']
export type AgtHome = S['AgtHome']
export type CardDecision = S['CardDecision']

const API = '/api/v1/agt'
const VISITOR_KEY = 'assistant.visitor'

/** 没登录时用来区分访客的本机编号（与基础查询共用），不含个人资料 */
function visitor(): string {
  let id = storage.get<string>(VISITOR_KEY)
  if (!id) storage.set(VISITOR_KEY, (id = newIdempotencyKey()))
  return id
}

/**
 * 一次对话的编号（S30）：后端只把同一编号的历史交给助手。每款桌游各记一个，过 6 小时或点"新对话"换新的。
 */
const CHAT_KEY = 'assistant.chats'
const CHAT_TTL_MS = 6 * 3600 * 1000
type Chats = Record<string, { id: string; at: number }>
const loadChats = (): Chats =>
  Object.fromEntries(Object.entries(storage.get<Chats>(CHAT_KEY) || {}).filter(([, c]) => Date.now() - c.at < CHAT_TTL_MS))
const NO_GAME = '-'

export const agentChat = {
  /** 取这次对话的编号，没有就生成；每次提问都会延长。页面上没有对话时换新的，免得带上看不到的旧对话 */
  touch: (edition?: string, empty = false): string => {
    const all = loadChats()
    const id = (!empty && all[edition ?? NO_GAME]?.id) || newIdempotencyKey()
    storage.set<Chats>(CHAT_KEY, { ...all, [edition ?? NO_GAME]: { id, at: Date.now() } })
    return id
  },
  clear: (edition?: string) => {
    const all = loadChats()
    delete all[edition ?? NO_GAME]
    storage.set<Chats>(CHAT_KEY, all)
  }
}

export interface TurnQuery {
  text: string
  chat_id?: string
  /** 上一条是点按钮查的：告诉后端是哪一类 */
  last_topic?: Topic
  /** 正在初次教学时带上本桌情况和正在看的单元（S31） */
  lesson?: components['schemas']['LessonAt']
  edition_id?: string
  rule_session_id?: string
  table_id?: string
}

/**
 * 门店助手（S27a，AGT-01）：一句话交给后端分流 —— 基础查询、规则问答或门店助手。
 * 门店助手要调用模型，可能等几十秒；服务端每轮最长 60 秒（Nginx 等 90 秒）。
 */
export const agt = {
  home: () => call<AgtHome>(`${API}/home?visitor=${encodeURIComponent(visitor())}`, { public: true }),
  turn: (q: TurnQuery) =>
    call<TurnOut>(`${API}/turns`, {
      method: 'POST',
      body: { text: q.text, edition_id: q.edition_id ?? null, rule_session_id: q.rule_session_id ?? null, table_id: q.table_id ?? null, visitor: visitor(), chat_id: q.chat_id ?? null, last_topic: q.last_topic ?? null, lesson: q.lesson ?? null },
      public: true,
      timeout: 90_000
    }),
  // S27b 待确认卡片：确认只核对卡片并交还参数，执行见 agtCards.ts
  confirmCard: (id: string) => call<CardDecision>(`${API}/cards/${id}/confirm`, { method: 'POST', idempotent: false }),
  cancelCard: (id: string) => call<CardDecision>(`${API}/cards/${id}/cancel`, { method: 'POST', idempotent: false }),
  reportCard: (id: string, ok: boolean, code?: string) =>
    call<void>(`${API}/cards/${id}/result`, { method: 'POST', body: { ok, code: code ?? null }, idempotent: false })
}
