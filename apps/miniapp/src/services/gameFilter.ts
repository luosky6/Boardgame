import type { components } from '@boardgame/api-client'

type TitleBrief = components['schemas']['TitleBrief']
type Term = components['schemas']['TermOut']

/** 全部桌游（C-19）的筛选条件；分类、机制存词表里的 ID / 名称 */
export interface GameFilter {
  category?: string
  sub?: string
  players?: number
  /** 难度档位 1~4；4 = 重度及以上 */
  difficulty?: number
  maxDuration?: number
  /** 机制名称，要求全部满足 */
  mechanics: string[]
}

type Part = 'category' | 'sub' | 'mechanics'

/** 一款桌游是否符合条件；skip 里的条件不看（用来数某一栏各选项的款数） */
export function matches(x: TitleBrief, f: GameFilter, skip: Part[] = []): boolean {
  const ids = x.category_ids ?? []
  if (f.category && !skip.includes('category') && !ids.includes(f.category)) return false
  if (f.sub && !skip.includes('sub') && !ids.includes(f.sub)) return false
  if (f.players && (f.players < x.min_players || f.players > x.max_players || x.skip_players.includes(f.players))) return false
  if (f.difficulty && (f.difficulty >= 4 ? x.difficulty < 4 : x.difficulty !== f.difficulty)) return false
  if (f.maxDuration && x.duration_min > f.maxDuration) return false
  return skip.includes('mechanics') || f.mechanics.every((m) => (x.mechanics ?? []).includes(m))
}

export interface TermCount {
  id: string
  name: string
  count: number
}

/** 有桌游的大类；停用的不显示；正选着的一直保留，搜索后没有桌游也能取消。选项按有没有桌游决定显示，款数跟着其他条件变 */
export function categoryOptions(items: TitleBrief[], terms: Term[], f: GameFilter): TermCount[] {
  return options(items, terms.filter((t) => t.kind === 'CATEGORY'), f, ['category', 'sub'], f.category)
}

/** 所选大类下有桌游的细分 */
export function subOptions(items: TitleBrief[], terms: Term[], f: GameFilter): TermCount[] {
  return f.category ? options(items, terms.filter((t) => t.kind === 'SUBCATEGORY' && t.parent_id === f.category), f, ['sub'], f.sub) : []
}

function options(items: TitleBrief[], terms: Term[], f: GameFilter, skip: Part[], selected?: string): TermCount[] {
  const has = (x: TitleBrief, t: Term) => (x.category_ids ?? []).includes(t.id)
  const rest = items.filter((x) => matches(x, f, skip))
  return terms
    .filter((t) => t.id === selected || (t.active && items.some((x) => has(x, t))))
    .map((t) => ({ id: t.id, name: t.name, count: rest.filter((x) => has(x, t)).length }))
}

/** 至少有一款桌游用到的机制 */
export function mechanicOptions(items: TitleBrief[]): string[] {
  return [...new Set(items.flatMap((x) => x.mechanics ?? []))]
}

/** 弹层里选了几项（不含大类和细分，那两行一直看得到） */
export const sheetCount = (f: GameFilter) => [f.players, f.difficulty, f.maxDuration].filter(Boolean).length + f.mechanics.length
