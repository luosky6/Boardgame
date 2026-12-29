/** 结算分数的填写过程（纯函数，test/score-sheet.test.mjs）。得分、名次、平局都由后端算，这里只管填了什么、下一格在哪。 */
import type { components } from '@boardgame/api-client'

type S = components['schemas']
export type SheetOut = S['SheetOut']
export type ScoreInput = S['ScoreInput']
export type ScoreResult = S['ScoreResult']
export type EndRule = NonNullable<ScoreInput['end']>
export type Item = SheetOut['items'][number]
export type Color = NonNullable<S['ScoreMatchIn']['labels'][number]>
export type Cell = number | boolean | string | (number | null)[] | null | undefined
export type Row = Record<string, Cell>

/** 本机记着的一局：连计分表一起存，填到一半发了新版也用原来那份算完 */
export interface Draft {
  sheet: Omit<SheetOut, 'art'>
  colors: (Color | null)[]
  /** 每轮、每人、每项 */
  rounds: Row[][]
  ties: Record<string, (number | null)[]>
  end?: EndRule
  /** 正在填第几轮、第几项 */
  round: number
  item: number
  /** 保存时选的同桌的人（第几位玩家 → 用户）。一起记着，回来再保存内容才不变 */
  mates?: Record<number, string>
  /** 上次点保存的内容和幂等键：没收到结果就退出，回来再保存仍是同一局 */
  once?: { body: string; key: string }
}

/** 填到一半的内容保留 7 天：离桌后还能从"我的对局"接着填（spec §4.4） */
export const TTL_MS = 7 * 24 * 3600 * 1000
export type Kept = Record<string, Draft & { on: number }>
export const alive = (all: Kept, now: number): Kept => Object.fromEntries(Object.entries(all).filter(([, k]) => k.sheet && k.rounds && now - k.on < TTL_MS))
/** 同一款桌游按到店分开存；店员速算没有到店 */
export const keyOf = (keep: string, visit?: string | null) => `${keep}/${visit ?? ''}`
/** 取不到计分表时用：这款桌游（这次到店）最近填的那份。不知道是哪次到店时，只认最近 6 小时的，免得拿出上次来玩的 */
export const latest = (all: Kept, keep: string, now: number, visit?: string): Draft | undefined =>
  Object.entries(all)
    .filter(([key, k]) => (visit ? key === keyOf(keep, visit) : key.startsWith(keyOf(keep)) && now - k.on < 6 * 3600 * 1000))
    .sort(([, a], [, b]) => b.on - a.on)[0]?.[1]

export const COLORS: Color[] = ['红', '蓝', '绿', '黄', '黑', '白', '紫'] // i18n-exempt 接口规定的取值，不直接显示

const blank = (n: number): Row[] => Array.from({ length: n }, () => ({}))

export function newDraft(got: SheetOut, players?: number): Draft {
  const { art: _art, ...sheet } = got
  const n = players ?? sheet.players ?? sheet.counts[0]
  return { sheet, colors: Array.from({ length: n }, (_, i) => COLORS[i] ?? null), rounds: [blank(n)], ties: {}, round: 0, item: 0 }
}

/** 这一格要按几次数字：成套符号每种一格 */
export const parts = (x: Item): number => (x.kind === 'SET' ? x.symbols.length : 1)
/** 用数字键盘填的项 */
export const typed = (x: Item): boolean => x.kind !== 'CHECK' && x.kind !== 'CHOICE'
export const range = (x: Item): [number, number] =>
  x.kind === 'SET' ? [0, x.max] : x.kind === 'TABLE' ? [0, x.over === 'REJECT' ? x.scores.length - 1 : 99] : x.kind === 'CHECK' || x.kind === 'CHOICE' ? [0, 0] : [x.min, x.max]

/** 没填的不当作 0 */
export const filled = (x: Item, cell: Cell): boolean =>
  x.kind === 'SET' ? Array.isArray(cell) && x.symbols.every((_, k) => cell[k] != null) : cell != null

export const read = (x: Item, cell: Cell, k = 0): number | null => {
  const v = x.kind === 'SET' ? (cell as (number | null)[] | undefined)?.[k] : cell
  return typeof v === 'number' ? v : null
}

const swap = <T>(list: T[], i: number, v: T): T[] => list.map((x, n) => (n === i ? v : x))

/** 改一格；改了数量，之前追问的同分数字就不算数了 */
export function put(d: Draft, player: number, x: Item, v: Cell, k = 0): Draft {
  const row = d.rounds[d.round][player]
  const cell = x.kind === 'SET' ? swap(x.symbols.map((_, i) => read(x, row[x.key], i)), k, v as number | null) : v
  return { ...d, ties: {}, rounds: swap(d.rounds, d.round, swap(d.rounds[d.round], player, { ...row, [x.key]: cell })) }
}

/** 按一次键盘。fresh：刚选中这一格，按数字是重新填，不接在旧数字后面 */
export function press(x: Item, was: number | null, key: string, fresh: boolean): number | null {
  const [lo, hi] = range(x)
  const fit = (n: number) => Math.max(lo, Math.min(hi, n))
  if (key === 'del') return was == null || fresh || Math.abs(was) < 10 ? null : Math.trunc(was / 10)
  if (key === 'inc') return fit((was ?? 0) + 1)
  if (key === 'dec') return fit((was ?? 0) - 1)
  if (key === 'neg') return fit(-(was ?? 0))
  const digit = Number(key)
  return fit(fresh || was == null ? digit : was < 0 ? was * 10 - digit : was * 10 + digit)
}

/** 这一项还没填的都填 0 */
export function fillZero(d: Draft, x: Item): Draft {
  const zero = range(x)[0] > 0 ? range(x)[0] : 0
  const rows = d.rounds[d.round].map((row) => ({
    ...row,
    [x.key]: x.kind === 'SET' ? x.symbols.map((_, k) => read(x, row[x.key], k) ?? 0) : (row[x.key] ?? zero)
  }))
  return { ...d, ties: {}, rounds: swap(d.rounds, d.round, rows) }
}

/** 这个选项已经被别人选满了 */
export const taken = (rows: Row[], x: Item, option: string, player: number): boolean => {
  const o = x.kind === 'CHOICE' ? x.options.find((y) => y.key === option) : undefined
  return !!o?.max_players && rows.filter((r, i) => i !== player && r[x.key] === option).length >= o.max_players
}

export const itemDone = (d: Draft, x: Item, round = d.round): boolean => d.rounds[round].every((r) => filled(x, r[x.key]))
export const roundDone = (d: Draft, round: number): boolean => d.sheet.items.every((x) => itemDone(d, x, round))

/** 第一个没填的格子 */
export function firstGap(d: Draft): { round: number; item: number; player: number; part: number } | undefined {
  for (let round = 0; round < d.rounds.length; round++)
    for (let item = 0; item < d.sheet.items.length; item++) {
      const x = d.sheet.items[item]
      const player = d.rounds[round].findIndex((r) => !filled(x, r[x.key]))
      if (player < 0) continue
      const cell = d.rounds[round][player][x.key]
      return { round, item, player, part: x.kind === 'SET' ? x.symbols.findIndex((_, k) => read(x, cell, k) == null) : 0 }
    }
  return undefined
}

export const touched = (d: Draft): boolean => d.rounds.some((r) => r.some((row) => Object.values(row).some((v) => (Array.isArray(v) ? v.some((n) => n != null) : v != null))))

/** 减少人数会清掉的列里有没有填过的 */
export const loses = (d: Draft, n: number): boolean => touched({ ...d, rounds: d.rounds.map((r) => r.slice(n)) })

export function resize(d: Draft, n: number): Draft {
  const fit = <T>(list: T[], make: (i: number) => T) => Array.from({ length: n }, (_, i) => (i < list.length ? list[i] : make(i)))
  const free = COLORS.filter((c) => !d.colors.slice(0, n).includes(c))
  return { ...d, ties: {}, mates: undefined, colors: fit(d.colors, () => free.shift() ?? null), rounds: d.rounds.map((r) => fit(r, () => ({}))) }
}

/** 选颜色：再点一次取消；别人正在用的换给自己，对方变成没选 */
export const paint = (d: Draft, player: number, c: Color): Draft => ({
  ...d,
  colors: d.colors.map((x, i) => (i === player ? (x === c ? null : c) : x === c ? null : x))
})

/** 最多记几轮，和后端一致 */
export const MAX_ROUNDS = 30
/** 删掉多记的最后一轮，回到上一轮 */
export const dropRound = (d: Draft): Draft => ({ ...d, ties: {}, rounds: d.rounds.slice(0, -1), round: d.rounds.length - 2, item: 0 })

export const addRound = (d: Draft): Draft => ({ ...d, ties: {}, rounds: [...d.rounds, blank(d.colors.length)], round: d.rounds.length, item: 0 })

/** 提交给后端的内容。成套符号没填全的当作没填 */
export const toInput = (d: Draft): ScoreInput => ({
  rounds: d.rounds.map((r) => r.map((row) => Object.fromEntries(d.sheet.items.filter((x) => filled(x, row[x.key])).map((x) => [x.key, row[x.key]])) as ScoreInput['rounds'][number][number])),
  ties: d.ties,
  end: d.end ?? null
})

/** 保存到我的对局的内容；早退保存（没到结束条件）要标明 */
export const toMatch = (d: Draft, early: boolean): S['ScoreMatchIn'] => ({
  input: toInput(d),
  labels: d.colors,
  mates: Object.entries(d.mates ?? {}).map(([column, user_id]) => ({ column: Number(column), user_id })),
  early,
  seat_id: d.sheet.seat_id
})

/** 这次保存用的幂等键：内容和上次一样就沿用，没收到结果再存仍是同一局 */
export const onceFor = (body: S['ScoreMatchIn'], last: Draft['once'], make: () => string): NonNullable<Draft['once']> => {
  const text = JSON.stringify(body)
  return last?.body === text ? last : { body: text, key: make() }
}

/** 比第二名多（少）几分；有同分时不显示 */
export function lead(r: ScoreResult): number | undefined {
  const all = r.players.map((p) => p.total)
  if (all.length < 2 || r.winners.length !== 1 || all.some((x) => x == null)) return undefined
  const mine = all[r.winners[0]]!
  const gap = Math.min(...all.filter((_, i) => i !== r.winners[0]).map((x) => Math.abs(x! - mine)))
  return gap || undefined
}
