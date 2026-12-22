import type { components } from '@boardgame/api-client'
import { call, type CallOptions } from '@/services/api'

/** S27b 门店助手卡片：指定幂等键和请求编号 */
type Via = Pick<CallOptions, 'idempotencyKey' | 'requestId'>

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

export {
  TICKET_TYPE as TICKET_TEXT,
  TICKET_STATUS,
  EXCEPTION_TYPE as EXCEPTION_TEXT,
  CHECKLIST_KIND,
  UNMET_KIND as UNMET_TEXT
} from '@boardgame/labels'



/** 顾客能发起的类型；RULES 只从桌游助手里发起，C-06 不单独放按钮 */
export const CUSTOMER_TYPES: CustomerTicketType[] = ['CALL', 'TEACH', 'RULES', 'CLEAN']
/** 店员新建工单可选的类型（归位由系统生成） */
export const STAFF_TYPES: TicketType[] = ['CALL', 'CHECKOUT_HELP', 'ORDER', 'TEACH', 'RULES', 'CLEAN', 'REPAIR', 'OTHER']

export const ops = {
  // 顾客
  call: (type: CustomerTicketType, via?: Via) => call<CustomerTicketResult>(`${API}/me/tickets`, { method: 'POST', body: { type }, ...via }),
  myTickets: () => call<MyTicket[]>(`${API}/me/tickets`),
  withdraw: (id: string) => call<MyTicket>(`${API}/me/tickets/${id}/cancel`, { method: 'POST' }),
  // 店员
  tickets: (view: 'open' | 'mine' | 'all') => call<Ticket[]>(`${API}/tickets?view=${view}`),
  create: (body: { type: TicketType; table_id?: string | null; note?: string | null }) => call<Ticket>(`${API}/tickets`, { method: 'POST', body }),
  claim: (id: string, via?: Via) => call<Ticket>(`${API}/tickets/${id}/claim`, { method: 'POST', ...via }),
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

