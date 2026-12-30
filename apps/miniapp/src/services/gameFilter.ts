import type { components } from '@boardgame/api-client'

type TitleBrief = components['schemas']['TitleBrief']
type Term = components['schemas']['TermOut']

/** 全部桌游（C-19）的筛选条件；大类存词表 ID，机制存名称（和 TitleBrief 一致） */
export interface GameFilter {
  category?: string
  mechanic?: string
  players?: number
  /** 难度档位 1~4；4 = 重度及以上 */
  difficulty?: number
  maxDuration?: number
}

const inCategory = (x: TitleBrief, id: string) => (x.category_ids ?? []).includes(id)
const hasMechanic = (x: TitleBrief, name: string) => (x.mechanics ?? []).includes(name)

/** 弹层里的条件：人数、难度、时长 */
function fits(x: TitleBrief, f: GameFilter): boolean {
  if (f.players && (f.players < x.min_players || f.players > x.max_players || x.skip_players.includes(f.players))) return false
  if (f.difficulty && (f.difficulty >= 4 ? x.difficulty < 4 : x.difficulty !== f.difficulty)) return false
  return !(f.maxDuration && x.duration_min > f.maxDuration)
}

export function matches(x: TitleBrief, f: GameFilter): boolean {
  return fits(x, f) && (!f.category || inCategory(x, f.category)) && (!f.mechanic || hasMechanic(x, f.mechanic))
}

/** 有桌游的大类；停用的不显示；正选着的一直保留，搜索后没有桌游也能取消 */
export function categoryOptions(items: TitleBrief[], terms: Term[], f: GameFilter): Term[] {
  return terms.filter((t) => t.kind === 'CATEGORY' && (t.id === f.category || (t.active && items.some((x) => inCategory(x, t.id)))))
}

/** 所选大类里用到的机制，桌游多的在前；款数跟着人数、难度、时长变，顺序不变 */
export function mechanicOptions(items: TitleBrief[], terms: Term[], f: GameFilter): { name: string; count: number }[] {
  const pool = items.filter((x) => !f.category || inCategory(x, f.category))
  return terms
    .filter((t) => t.kind === 'MECHANIC')
    .map((t) => {
      const all = pool.filter((x) => hasMechanic(x, t.name))
      return { name: t.name, active: t.active, total: all.length, count: all.filter((x) => fits(x, f)).length }
    })
    .filter((m) => m.name === f.mechanic || (m.active && m.total > 0))
    .sort((a, b) => b.total - a.total)
    .map(({ name, count }) => ({ name, count }))
}

/** 弹层里选了几项（大类和机制那两行一直看得到，不算） */
export const sheetCount = (f: GameFilter) => [f.players, f.difficulty, f.maxDuration].filter(Boolean).length
