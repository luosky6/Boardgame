import type { components } from '@boardgame/api-client'
import { call } from '@/services/api'

export type Ticket = components['schemas']['ServiceTicketOut']
export type MyTicket = components['schemas']['MyTicketOut']
export type CustomerTicketResult = components['schemas']['CustomerTicketResult']
export type ExceptionCase = components['schemas']['ExceptionOut']
export type OpsSettings = components['schemas']['OpsSettings']
export type ChecklistToday = components['schemas']['ChecklistToday']
export type Handover = components['schemas']['HandoverOut']
export type HandoverSummary = components['schemas']['HandoverSummary']
export type Registration = components['schemas']['RegistrationOut']
export type RegistrationIn = components['schemas']['RegistrationIn']
export type WorkReport = components['schemas']['WorkReport']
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
  PAID_ON_VOID: '作废后到账',
  RENTAL_OVERDUE: '租借逾期',
  DEVICE_OFFLINE: '设备离线'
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
  complete: (id: string, teach?: { title_id?: string | null; players?: number | null }) =>
    call<Ticket>(`${API}/tickets/${id}/complete`, { method: 'POST', body: teach }),
  cancel: (id: string, reason: string) => call<Ticket>(`${API}/tickets/${id}/cancel`, { method: 'POST', body: { reason } }),
  assign: (id: string, staffId: string) => call<Ticket>(`${API}/tickets/${id}/assign`, { method: 'POST', body: { staff_id: staffId } }),
  exceptions: (view: 'open' | 'recent') => call<ExceptionCase[]>(`${API}/exceptions?view=${view}`),
  dismiss: (id: string, reason: string) => call<ExceptionCase>(`${API}/exceptions/${id}/dismiss`, { method: 'POST', body: { reason } }),
  // S8b 检查清单、交接班、登记、工作记录
  settings: () => call<OpsSettings>(`${API}/settings`),
  checklists: () => call<ChecklistToday[]>(`${API}/checklists/today`),
  check: (templateId: string, key: string, done: boolean, note?: string | null) =>
    call<ChecklistToday>(`${API}/checklists/${templateId}/items/${key}`, { method: 'POST', body: { done, note: note || null } }),
  handoverPreview: () => call<HandoverSummary>(`${API}/handovers/preview`),
  handovers: () => call<Handover[]>(`${API}/handovers`),
  handOver: (note: string) => call<Handover>(`${API}/handovers`, { method: 'POST', body: { note: note || null } }),
  acknowledge: (id: string) => call<Handover>(`${API}/handovers/${id}/acknowledge`, { method: 'POST' }),
  cancelHandover: (id: string) => call<Handover>(`${API}/handovers/${id}/cancel`, { method: 'POST' }),
  registrations: () => call<Registration[]>(`${API}/registrations`),
  register: (body: RegistrationIn) => call<Registration>(`${API}/registrations`, { method: 'POST', body }),
  unregister: (kind: Registration['kind'], id: string) => call<void>(`${API}/registrations/${kind}/${id}`, { method: 'DELETE' }),
  myWork: (start: string, end: string) => call<WorkReport>(`${API}/me/work?start=${start}&end=${end}`),
  want: (titleId: string) => call<{ existing: boolean }>(`${API}/me/wants`, { method: 'POST', body: { title_id: titleId } })
}

export const CHECKLIST_KIND: Record<ChecklistToday['kind'], string> = { OPEN: '开店', DAILY: '日常', CLOSE: '闭店' }
export const UNMET_TEXT: Record<'TABLE_FULL' | 'GAME_UNAVAILABLE' | 'OTHER', string> = {
  TABLE_FULL: '满桌被拒',
  GAME_UNAVAILABLE: '想玩的桌游没有',
  OTHER: '其他'
}
