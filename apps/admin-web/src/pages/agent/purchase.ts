/**
 * 采购入库卡片的纯逻辑（S27e）：卡片内容 → 可编辑的表单 → 核对 → 整单入库的请求。
 * 不依赖 React，便于 node:test 直接测试。
 */
import type { components } from '@boardgame/api-client'
import { fenToYuan, yuanToFen } from '../../money.ts'

export type PurchaseOrder = components['schemas']['PurchaseOrderIn']

export interface Choice {
  kind: 'EDITION' | 'NEW_EDITION' | 'NEW_TITLE'
  edition_id?: string
  title_id?: string
  title?: string
  code?: string
  edition?: string
  language?: string
  copies?: number
}
interface NewTitle {
  name: string
  base_name: string | null
  min_players: number | null
  max_players: number | null
  duration_min: number | null
  difficulty: number | null
  aliases?: string[]
  cover_url?: string | null
  rules_summary?: string | null
  term_ids?: string[]
}
export interface Line {
  name: string
  count: number
  unit_price_fen: number | null
  choices: Choice[]
  pick: number | null
  title: NewTitle
  edition: { name: string; language: string; publisher: string | null }
  notes: string[]
}
export interface Display {
  lines: Line[]
  purchased_on: string | null
  purchase_channel: string | null
  stated_total_fen: number | null
}

/** 输入框里都是文字，提交前再核对和换算 */
export interface Row {
  keep: boolean
  count: string
  price: string
  pick: number | null
  title: string
  base: string
  min: string
  max: string
  minutes: string
  difficulty: string
  edition: string
  language: string
  publisher: string
}
export interface Form {
  day: string
  channel: string
  rows: Row[]
}

const str = (v: string | number | null | undefined) => (v === null || v === undefined ? '' : String(v))

export function initForm(d: Display): Form {
  return {
    day: d.purchased_on ?? '',
    channel: d.purchase_channel ?? '',
    rows: d.lines.map((x) => ({
      keep: true,
      count: String(x.count),
      price: x.unit_price_fen === null ? '' : fenToYuan(x.unit_price_fen),
      pick: x.pick,
      title: x.title.name,
      base: str(x.title.base_name),
      min: str(x.title.min_players),
      max: str(x.title.max_players),
      minutes: str(x.title.duration_min),
      difficulty: str(x.title.difficulty),
      edition: x.edition.name,
      language: x.edition.language,
      publisher: str(x.edition.publisher)
    }))
  }
}

/** 整数且在范围内，否则 null */
export function int(text: string, lo: number, hi: number): number | null {
  if (!/^\d{1,5}$/.test(text.trim())) return null
  const n = Number(text)
  return n >= lo && n <= hi ? n : null
}

export type Problem = 'PICK' | 'COUNT' | 'PRICE' | 'TITLE' | 'EDITION'

/** 这一行还缺什么；空数组表示可以入库 */
export function problemsOf(line: Line, r: Row): Problem[] {
  if (!r.keep) return []
  const out: Problem[] = []
  const kind = r.pick === null ? undefined : line.choices[r.pick]?.kind
  if (!kind) out.push('PICK')
  if (int(r.count, 1, 50) === null) out.push('COUNT')
  if (r.price.trim() && yuanToFen(r.price) === null) out.push('PRICE')
  if (kind === 'NEW_TITLE') {
    const min = int(r.min, 1, 99)
    const max = int(r.max, 1, 99)
    const ok = r.title.trim() && min !== null && max !== null && min <= max
    if (!ok || int(r.minutes, 1, 1440) === null || int(r.difficulty, 1, 5) === null) out.push('TITLE')
  }
  if (kind && kind !== 'EDITION' && !(r.edition.trim() && r.language.trim())) out.push('EDITION')
  return out
}

/** 去掉的行不算；没写单价的按 0 计入合计，另外给出有几行没写 */
export function totals(f: Form): { boxes: number; fen: number; unpriced: number } {
  let boxes = 0
  let fen = 0
  let unpriced = 0
  for (const r of f.rows.filter((x) => x.keep)) {
    const n = int(r.count, 1, 50) ?? 0
    const p = yuanToFen(r.price)
    boxes += n
    fen += n * (p ?? 0)
    if (p === null) unpriced += 1
  }
  return { boxes, fen, unpriced }
}

/** 可以提交时返回请求体，否则 null */
export function toOrder(d: Display, f: Form): PurchaseOrder | null {
  const kept = d.lines.map((line, i) => ({ line, r: f.rows[i] })).filter((x) => x.r.keep)
  if (!kept.length || kept.some((x) => problemsOf(x.line, x.r).length)) return null
  if (totals(f).boxes > 200) return null
  return {
    purchased_on: f.day || null,
    purchase_channel: f.channel || null,
    lines: kept.map(({ line, r }) => {
      const c = line.choices[r.pick as number]
      const base = { count: Number(r.count), unit_price_fen: r.price.trim() ? yuanToFen(r.price) : null }
      if (c.kind === 'EDITION') return { ...base, edition_id: c.edition_id }
      const edition = { name: r.edition.trim(), language: r.language.trim(), publisher: r.publisher.trim() || null }
      if (c.kind === 'NEW_EDITION') return { ...base, title_id: c.title_id, edition }
      const { aliases, cover_url, rules_summary, term_ids } = line.title
      const title = {
        name: r.title.trim(),
        base_name: r.base.trim() || null,
        min_players: Number(r.min),
        max_players: Number(r.max),
        duration_min: Number(r.minutes),
        difficulty: Number(r.difficulty),
        ...(aliases && { aliases }),
        ...(cover_url && { cover_url }),
        ...(rules_summary && { rules_summary }),
        ...(term_ids && { term_ids })
      }
      return { ...base, title, edition } as PurchaseOrder['lines'][number]
    })
  }
}
