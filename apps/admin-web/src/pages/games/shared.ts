import type { Tone } from '../../components/Detail'
import { useQuery } from '@tanstack/react-query'
import { N_ } from '../../i18n'
import { api, unwrap, type Schemas } from '../../api'

export type TitleBrief = Schemas['TitleBrief']
export type TitleDetail = Schemas['TitleDetail']
export type Term = Schemas['TermOut']
export type Copy = Schemas['CopyOut']
export type CopyDetail = Schemas['CopyDetail']
export type CopyStatus = Copy['status']
/** 状态接口能直接设的状态；在桌、待归位只能经登记、释放产生（S6） */
export type ManualStatus = Schemas['CopyStatusIn']['status']

export const STATUS: Record<CopyStatus, { label: string; theme: 'success' | 'warning' | 'danger' | 'default'; tone: Tone }> = {
  ON_SHELF: { label: N_('在架'), theme: 'success', tone: 'green' },
  ON_TABLE: { label: N_('在桌'), theme: 'default', tone: 'blue' },
  TO_RESHELVE: { label: N_('待归位'), theme: 'warning', tone: 'orange' },
  INSPECTION: { label: N_('检查中'), theme: 'warning', tone: 'orange' },
  MAINTENANCE: { label: N_('维修中'), theme: 'danger', tone: 'red' },
  RETIRED: { label: N_('已退役'), theme: 'default', tone: 'gray' },
  RENTED: { label: N_('已租出'), theme: 'warning', tone: 'violet' }
}

/** 与后端状态机一致（最终以后端校验为准）；退役需要填原因 */
export const TRANSITIONS: Record<CopyStatus, ManualStatus[]> = {
  ON_SHELF: ['INSPECTION', 'MAINTENANCE', 'RETIRED'],
  ON_TABLE: ['MAINTENANCE'],
  TO_RESHELVE: ['INSPECTION'],
  INSPECTION: ['ON_SHELF', 'MAINTENANCE'],
  MAINTENANCE: ['ON_SHELF', 'RETIRED'],
  RETIRED: [],
  RENTED: [] // 租出、归还只在店员端 S-15（S12b）
}

export const RELATION = {
  REQUIRES: N_('需要'),
  COMPATIBLE_WITH: N_('兼容'),
  LANGUAGE_VARIANT_OF: N_('另一语言版本')
} as const

export const players = (t: { min_players: number; max_players: number }) =>
  t.min_players === t.max_players ? `${t.min_players}` : `${t.min_players}~${t.max_players}`

/** 全部作品（含下架），供下拉选择 */
export function useAllTitles() {
  return useQuery({
    queryKey: ['gam', 'titles', 'all'],
    queryFn: () => unwrap(api.GET('/api/v1/gam/titles', { params: { query: {} } }))
  })
}

export function useTitle(id?: string) {
  return useQuery({
    queryKey: ['gam', 'title', id],
    enabled: !!id,
    queryFn: () => unwrap(api.GET('/api/v1/gam/titles/{title_id}', { params: { path: { title_id: id! } } }))
  })
}

export function useTerms() {
  return useQuery({ queryKey: ['gam', 'terms'], queryFn: () => unwrap(api.GET('/api/v1/gam/vocabulary')) })
}

/** 货架的层（入库和归属只能选层） */
export function useLayers() {
  return useQuery({
    queryKey: ['shelves'],
    queryFn: () => unwrap(api.GET('/api/v1/str/shelves')),
    select: (all) => all.filter((s) => s.parent_id).sort((a, b) => a.code.localeCompare(b.code))
  })
}
