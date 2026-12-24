/** 讲解页签的纯逻辑（S31）：条件怎么说、检查结果怎么归并。不依赖 React。 */
import type { Schemas } from '../../api'

type When = Schemas['LessonWhen']
type Row = Schemas['LessonCheckRow']

/** 人数：2~4 人 / 4 人起 / 最多 2 人；空 = 不限 */
export function playersOf(w: Pick<When, 'min_players' | 'max_players'>): { min?: number; max?: number } | undefined {
  const [min, max] = [w.min_players ?? undefined, w.max_players ?? undefined]
  return min || max ? { min, max } : undefined
}

/** 同一种扩展组合、问题相同的人数归到一起，没问题的不列；连续的人数写成 2~4 */
export function gaps(rows: Row[]): { exts: string[]; players: string; issues: string[] }[] {
  const out: { key: string; exts: string[]; players: number[]; issues: string[] }[] = []
  for (const r of rows) {
    if (!r.issues.length) continue
    const key = JSON.stringify([r.exts, r.issues])
    const had = out.find((x) => x.key === key)
    if (had) had.players.push(r.players)
    else out.push({ key, exts: r.exts, players: [r.players], issues: r.issues })
  }
  return out.map((x) => ({ exts: x.exts, issues: x.issues, players: ranges(x.players) }))
}

export function ranges(list: number[]): string {
  const parts: [number, number][] = []
  for (const n of [...list].sort((a, b) => a - b)) {
    const last = parts.at(-1)
    if (last && n === last[1] + 1) last[1] = n
    else parts.push([n, n])
  }
  return parts.map(([a, b]) => (a === b ? `${a}` : `${a}~${b}`)).join('、')
}

/** 上移、下移后的顺序；到头了返回原样 */
export function moved(ids: string[], id: string, by: -1 | 1): string[] {
  const at = ids.indexOf(id)
  const to = at + by
  if (at < 0 || to < 0 || to >= ids.length) return ids
  const out = [...ids]
  ;[out[at], out[to]] = [out[to], out[at]]
  return out
}
