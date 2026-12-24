/** 初次教学的走法（纯函数，test/lesson-flow.test.mjs）。选哪些单元由后端决定，这里只管走到哪一步。 */
import type { components } from '@boardgame/api-client'

export type LessonPath = components['schemas']['LessonPathOut']
export type UnitRow = LessonPath['units'][number]

/** 本机记住的进度；换桌游各记各的 */
export interface Learning {
  players?: number
  exts?: string[]
  role?: string
  /** 完整教学：“用到再看”的也接着讲；否则边玩边学 */
  full: boolean
  /** 看过的单元和当时的标识，后端据此指出哪一步改过 */
  seen: Record<string, string>
  /** 正在看的单元；空 = 开局前的已看完，或还没开始 */
  at?: string
}

/** 要逐个走完的单元。没确认的跳过，看完后在列表里注明请店员讲 */
export const queue = (units: UnitRow[], full: boolean): UnitRow[] => units.filter((u) => u.available && (full || u.stage !== 'LATER'))

export type Step = { unit: UnitRow; n: number; total: number; updated: boolean }

const stepOf = (list: UnitRow[], i: number): Step | undefined => (list[i] ? { unit: list[i], n: i + 1, total: list.length, updated: list[i].changed } : undefined)

/** 接下来看哪一步：看过又改过的先重看，其次第一个没看过的；都看完返回空 */
export function next(units: UnitRow[], me: Pick<Learning, 'full' | 'seen'>): Step | undefined {
  const list = queue(units, me.full)
  const changed = list.findIndex((u) => u.changed)
  return stepOf(list, changed >= 0 ? changed : list.findIndex((u) => !(u.id in me.seen)))
}

/** 从正在看的这一步往前或往后；正在看的已被删掉或不适用时按没看过的接着走 */
export function move(units: UnitRow[], me: Pick<Learning, 'full' | 'seen'>, from: string, by: -1 | 1): Step | undefined {
  const list = queue(units, me.full)
  const changed = list.findIndex((u) => u.changed)
  if (by > 0 && changed >= 0) return stepOf(list, changed)
  const at = list.findIndex((u) => u.id === from)
  return at < 0 ? next(units, me) : stepOf(list, at + by)
}

const SEEN_MAX = 80

/** 对上现在的单元：规则库换了新版，单元编号会变，内容没变的按标识接上；对不上的旧记录只留到上限 */
export function adopt(me: Learning, units: UnitRow[]): Learning {
  const seen: Record<string, string> = {}
  const rest = { ...me.seen }
  let at = me.at
  units.forEach((u) => {
    const old = u.id in rest ? u.id : Object.keys(rest).find((k) => rest[k] === u.rev && !units.some((x) => x.id === k))
    if (!old) return
    seen[u.id] = rest[old]
    delete rest[old]
    if (old === me.at) at = u.id
  })
  // 别的角色、人数看过的不在这份目录里，也留着
  Object.keys(rest)
    .slice(0, Math.max(0, SEEN_MAX - units.length))
    .forEach((k) => {
      seen[k] = rest[k]
    })
  return { ...me, seen, at }
}

/** 回到正在看的那一步 */
export function current(units: UnitRow[], me: Learning): Step | undefined {
  const list = queue(units, me.full)
  const at = list.findIndex((u) => u.id === me.at)
  return at < 0 ? next(units, me) : stepOf(list, at)
}

/** 换了人数、扩展或角色：看过的保留，从没看过的接着学 */
export const started = (me: Pick<Learning, 'seen'>): boolean => Object.keys(me.seen).length > 0
