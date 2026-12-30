/** 初次教学的走法（纯函数，test/lesson-flow.test.mjs）。选哪些单元由后端决定，这里只管走到哪一步。 */
import type { components } from '@boardgame/api-client'

export type LessonPath = components['schemas']['LessonPathOut']
export type UnitRow = LessonPath['units'][number]

/** 本机记住的进度；换桌游各记各的 */
export interface Learning {
  players?: number
  exts?: string[]
  role?: string
  /** 看过的单元和当时的标识，后端据此指出哪一步改过 */
  seen: Record<string, string>
  /** 正在看的单元；空 = 开局前的已看完，或还没开始 */
  at?: string
  /** 选了“直接开始玩”：跳过的那份第一回合的标识，不再问；换了角色或内容改过才再问 */
  skipped?: string
  /** 开始一步步学了；只从目录翻看过几段的不算 */
  begun?: boolean
}

/** 要逐个走完的单元：主要机制和自己的角色。没确认的跳过，看完后在列表里注明请店员讲 */
export const queue = (units: UnitRow[]): UnitRow[] => units.filter((u) => u.available && u.stage !== 'LATER' && u.kind !== 'DEMO')

/** 讲完后可选的“跟着走一回合”：选了角色的优先用角色那份；没选时只用共用的，各角色的在列表里选 */
export function demo(units: UnitRow[], role?: string): UnitRow | undefined {
  const list = units.filter((u) => u.available && u.kind === 'DEMO')
  return (role && list.find((u) => u.stage === 'ROLE')) || list.find((u) => u.stage === 'OPENING')
}

/** 讲完后要不要问“跟着走一回合”：走过或跳过的不再问 */
export const offer = (first: UnitRow | undefined, me: Pick<Learning, 'seen' | 'skipped'>): boolean => !!first && !(first.id in me.seen) && me.skipped !== first.rev

/** 等店长再核对、这次跳过的主要机制和角色单元 */
export const skipped = (units: UnitRow[]): UnitRow[] => units.filter((u) => !u.available && u.stage !== 'LATER' && u.kind !== 'DEMO')

/** 这一步前面紧挨着跳过了哪些：在这一步上说明请店员讲 */
export function before(units: UnitRow[], id: string): UnitRow[] {
  const at = units.findIndex((u) => u.id === id)
  let from = at
  while (from > 0 && !queue([units[from - 1]]).length) from--
  return skipped(units.slice(from, Math.max(at, 0)))
}

export type Step = { unit: UnitRow; n: number; total: number; updated: boolean }

const stepOf = (list: UnitRow[], i: number): Step | undefined => (list[i] ? { unit: list[i], n: i + 1, total: list.length, updated: list[i].changed } : undefined)

/** 接下来看哪一步：看过又改过的先重看，其次第一个没看过的；都看完返回空 */
export function next(units: UnitRow[], me: Pick<Learning, 'seen'>): Step | undefined {
  const list = queue(units)
  const changed = list.findIndex((u) => u.changed)
  return stepOf(list, changed >= 0 ? changed : list.findIndex((u) => !(u.id in me.seen)))
}

/** 从正在看的这一步往前或往后；正在看的已被删掉或不适用时按没看过的接着走 */
export function move(units: UnitRow[], me: Pick<Learning, 'seen'>, from: string, by: -1 | 1): Step | undefined {
  const list = queue(units)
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

/** 单独打开的单元看完后：学到一半的回到那一步，否则接着没看过的，都看完返回空 */
export function back(units: UnitRow[], me: Learning): Step | undefined {
  const list = queue(units)
  const at = list.findIndex((u) => u.id === me.at)
  return at < 0 ? next(units, me) : stepOf(list, at)
}

/** 回到正在看的那一步；第一回合和用到再看的不在步骤里，直接打开那个单元 */
export const current = (units: UnitRow[], me: Learning): Step | UnitRow | undefined => {
  const at = units.find((u) => u.id === me.at && u.available)
  return at && !queue(units).includes(at) ? at : back(units, me)
}

/** 目录的一章：连续的同类单元放一起，顺序就是讲解的顺序 */
export type Chapter = { kind: UnitRow['kind']; units: UnitRow[] }
export type Stage = UnitRow['stage']

/** 目录（S35）：开局前、我的角色、用到再看各一组，没有内容的组不列 */
export function contents(units: UnitRow[]): { stage: Stage; chapters: Chapter[] }[] {
  return (['OPENING', 'ROLE', 'LATER'] as const)
    .map((stage) => {
      const chapters: Chapter[] = []
      for (const u of units.filter((x) => x.stage === stage)) {
        const last = chapters[chapters.length - 1]
        if (last?.kind === u.kind) last.units.push(u)
        else chapters.push({ kind: u.kind, units: [u] })
      }
      return { stage, chapters }
    })
    .filter((g) => g.chapters.length)
}

/** 目录里有哪些种类，按讲解模板的顺序；用来只看一类（S53） */
export const kindsOf = (units: UnitRow[]): UnitRow['kind'][] =>
  (['GOAL', 'SETUP', 'TURN', 'ACTION', 'END', 'PITFALL', 'ROLE', 'DEMO'] as const).filter((k) => units.some((u) => u.kind === k))

/** 从目录打开一段后接着看下一段：同一组里的下一个 */
export function following(units: UnitRow[], id: string): UnitRow | undefined {
  const me = units.find((u) => u.id === id)
  const list = units.filter((u) => u.available && u.stage === me?.stage)
  const at = list.findIndex((u) => u.id === id)
  return at < 0 ? undefined : list[at + 1]
}

/** 学到第几步；还没开始或已学完返回空 */
export function reached(units: UnitRow[], me: Pick<Learning, 'at'>): Step | undefined {
  const list = queue(units)
  return me.at ? stepOf(list, list.findIndex((u) => u.id === me.at)) : undefined
}

/** 换了人数、扩展或角色：看过的保留，从没看过的接着学。只翻过目录的不算学过，仍从第一步开始 */
export const started = (me: Pick<Learning, 'begun' | 'at'>): boolean => !!(me.begun || me.at)

/** 从目录打开一段：只记看过，不改学到第几步 */
export const browsed = (me: Learning, unit: Pick<UnitRow, 'id' | 'rev'>): Learning => ({ ...me, seen: { ...me.seen, [unit.id]: unit.rev } })
