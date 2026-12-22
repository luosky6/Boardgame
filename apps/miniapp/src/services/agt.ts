import type { components } from '@boardgame/api-client'
import { storage } from '@/adapters'
import { call, newIdempotencyKey } from '@/services/api'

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

export interface TurnQuery {
  text: string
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
      body: { text: q.text, edition_id: q.edition_id ?? null, rule_session_id: q.rule_session_id ?? null, table_id: q.table_id ?? null, visitor: visitor() },
      public: true,
      timeout: 90_000
    }),
  // S27b 待确认卡片：确认只核对卡片并交还参数，执行见 agtCards.ts
  confirmCard: (id: string) => call<CardDecision>(`${API}/cards/${id}/confirm`, { method: 'POST', idempotent: false }),
  cancelCard: (id: string) => call<CardDecision>(`${API}/cards/${id}/cancel`, { method: 'POST', idempotent: false }),
  reportCard: (id: string, ok: boolean, code?: string) =>
    call<void>(`${API}/cards/${id}/result`, { method: 'POST', body: { ok, code: code ?? null }, idempotent: false })
}
