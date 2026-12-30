import { useQuery } from '@tanstack/react-query'
import { api, unwrap, type Schemas } from '../../api'

export type TitleBrief = Schemas['TitleBrief']
export type TitleDetail = Schemas['TitleDetail']
export type Term = Schemas['TermOut']
export type Copy = Schemas['CopyOut']
export type CopyDetail = Schemas['CopyDetail']
export type CopyStatus = Copy['status']
/** 状态接口能直接设的状态；在桌、待归位只能经登记、释放产生（S6） */
export type ManualStatus = Schemas['CopyStatusIn']['status']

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

export const players = (t: { min_players: number; max_players: number; skip_players?: number[] }) =>
  t.skip_players?.length
    ? Array.from({ length: t.max_players - t.min_players + 1 }, (_, i) => t.min_players + i)
        .filter((n) => !t.skip_players?.includes(n))
        .join('/')
    : t.min_players === t.max_players ? `${t.min_players}` : `${t.min_players}~${t.max_players}`

/** 全部作品（含下架和只在资料库的），供下拉选择 */
export function useAllTitles() {
  return useQuery({
    queryKey: ['gam', 'titles', 'all'],
    queryFn: () => unwrap(api.GET('/api/v1/gam/titles', { params: { query: { include_catalog: true } } }))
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

/** 作品的分类（S54）：大类（细分、细分），如「聚会（记忆、猜词联想）」 */
export function categoryNames(terms: Term[], ids: string[] = []): string {
  const has = terms.filter((x) => ids.includes(x.id))
  return has
    .filter((x) => x.kind === 'CATEGORY')
    .map((c) => {
      const subs = has.filter((x) => x.parent_id === c.id).map((x) => x.name)
      return subs.length ? `${c.name}（${subs.join('、')}）` : c.name
    })
    .join('；')
}

/** 集石机制名称 → 本店机制（S28d） */
export function useAliases() {
  return useQuery({ queryKey: ['gam', 'aliases'], queryFn: () => unwrap(api.GET('/api/v1/gam/mechanic-aliases')) })
}

/** 货架的层（入库和归属只能选层） */
export function useLayers() {
  return useQuery({
    queryKey: ['shelves'],
    queryFn: () => unwrap(api.GET('/api/v1/str/shelves')),
    select: (all) => all.filter((s) => s.parent_id).sort((a, b) => a.code.localeCompare(b.code))
  })
}
