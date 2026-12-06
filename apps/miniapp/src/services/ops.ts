import type { components } from '@boardgame/api-client'
import { call } from '@/services/api'

export type Ticket = components['schemas']['ServiceTicketOut']
export type MyTicket = components['schemas']['MyTicketOut']
export type CustomerTicketResult = components['schemas']['CustomerTicketResult']
export type ExceptionCase = components['schemas']['ExceptionOut']
export type OpsSettings = components['schemas']['OpsSettings']
export type TicketType = Ticket['type']
export type CustomerTicketType = MyTicket['type']

const API = '/api/v1/ops'

export const TICKET_TEXT: Record<TicketType, string> = {
  CALL: '呼叫店员',
  CHECKOUT_HELP: '结账协助',
  ORDER: '点单',
  TEACH: '教学',
  RULES: '规则讲解',
  CLEAN: '清理',
  RESHELVE: '归位',
  REPAIR: '维修',
  OTHER: '其他'
}

export const TICKET_STATUS: Record<Ticket['status'], string> = {
  OPEN: '待处理',
  IN_PROGRESS: '处理中',
  DONE: '已完成',
  CANCELLED: '已取消'
}

export const EXCEPTION_TEXT: Record<ExceptionCase['type'], string> = {
  DEBT: '欠款',
  BAD_DEBT: '坏账',
  OVERTIME_SEAT: '超时未结账',
  PAYMENT_MISMATCH: '支付金额不符',
  PAID_ON_VOID: '作废后到账'
}

export const CUSTOMER_TYPES: CustomerTicketType[] = ['CALL', 'TEACH', 'RULES', 'CLEAN']
/** 店员新建工单可选的类型（归位由系统生成） */
export const STAFF_TYPES: TicketType[] = ['CALL', 'CHECKOUT_HELP', 'ORDER', 'TEACH', 'RULES', 'CLEAN', 'REPAIR', 'OTHER']

export const ops = {
  // 顾客
  call: (type: CustomerTicketType) => call<CustomerTicketResult>(`${API}/me/tickets`, { method: 'POST', body: { type } }),
  myTickets: () => call<MyTicket[]>(`${API}/me/tickets`),
  withdraw: (id: string) => call<MyTicket>(`${API}/me/tickets/${id}/cancel`, { method: 'POST' }),
  // 店员
  tickets: (view: 'open' | 'mine' | 'all') => call<Ticket[]>(`${API}/tickets?view=${view}`),
  create: (body: { type: TicketType; table_id?: string | null; note?: string | null }) => call<Ticket>(`${API}/tickets`, { method: 'POST', body }),
  claim: (id: string) => call<Ticket>(`${API}/tickets/${id}/claim`, { method: 'POST' }),
  release: (id: string) => call<Ticket>(`${API}/tickets/${id}/release`, { method: 'POST' }),
  complete: (id: string) => call<Ticket>(`${API}/tickets/${id}/complete`, { method: 'POST' }),
  cancel: (id: string, reason: string) => call<Ticket>(`${API}/tickets/${id}/cancel`, { method: 'POST', body: { reason } }),
  assign: (id: string, staffId: string) => call<Ticket>(`${API}/tickets/${id}/assign`, { method: 'POST', body: { staff_id: staffId } }),
  exceptions: (view: 'open' | 'recent') => call<ExceptionCase[]>(`${API}/exceptions?view=${view}`),
  dismiss: (id: string, reason: string) => call<ExceptionCase>(`${API}/exceptions/${id}/dismiss`, { method: 'POST', body: { reason } })
}
