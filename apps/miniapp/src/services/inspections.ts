import type { components } from '@boardgame/api-client'
import { call } from '@/services/api'

export type Inspection = components['schemas']['InspectionOut']
export type InspectionResult = NonNullable<Inspection['result']>

const API = '/api/v1/gam'

export const INSPECT_REASON: Record<Inspection['reason'], string> = { USAGE: '使用次数到了', AGE: '间隔天数到了', MANUAL: '手动发起' }
export const INSPECT_RESULT: Record<InspectionResult, string> = { OK: '完好', MISSING: '缺件', DAMAGED: '损坏' }

/** S13c：配件检查任务（GAM-09）。缺件、损坏由后端送修并开维修记录。 */
export const inspections = {
  list: (status: 'OPEN' | 'DONE' | 'CANCELLED', copyId?: string) =>
    call<Inspection[]>(`${API}/inspections?status=${status}${copyId ? `&copy_id=${copyId}` : ''}`),
  create: (copyId: string) => call<Inspection>(`${API}/copies/${copyId}/inspections`, { method: 'POST' }),
  complete: (id: string, body: { result: InspectionResult; note: string | null; missing: string[] }) =>
    call<Inspection>(`${API}/inspections/${id}/complete`, { method: 'POST', body }),
  cancel: (id: string, reason: string) => call<Inspection>(`${API}/inspections/${id}/cancel`, { method: 'POST', body: { reason } })
}
