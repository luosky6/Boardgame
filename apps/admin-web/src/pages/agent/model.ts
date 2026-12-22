/**
 * 店长工作台的纯逻辑（S27d）：SSE 解析、很小的 markdown 解析、条目分组、会话按日期分组。
 * 不依赖 React，便于 node:test 直接测试。
 */

export interface Entry {
  seq: number
  turn_id: string | null
  kind: string // ASK / STEP / ANSWER / RESULT / CARD / LINK / JOB / NOTE
  data: Record<string, unknown>
  created_at: string
}

export type LiveEvent =
  | { type: 'entry'; entry: Entry }
  | { type: 'delta'; text: string }
  | { type: 'step'; tool: string }
  | { type: 'stopping' }
  | { type: 'done' }

/** 把收到的文本切成完整事件；不完整的留到下次（返回 rest） */
export function parseSse(buffer: string): { events: LiveEvent[]; rest: string } {
  const parts = buffer.split('\n\n')
  const rest = parts.pop() ?? ''
  const events: LiveEvent[] = []
  for (const part of parts) {
    const data = part
      .split('\n')
      .filter((l) => l.startsWith('data:'))
      .map((l) => l.slice(5).trimStart())
      .join('\n')
    if (!data) continue // 心跳 ": ping"
    try {
      events.push(JSON.parse(data) as LiveEvent)
    } catch {
      // 不完整或不是 JSON：丢掉
    }
  }
  return { events, rest }
}

// ---------- 很小的 markdown：只认表格、列表、段落和 **加粗**，不插 HTML ----------

export type Inline = { text: string; bold: boolean }
export type Block =
  | { kind: 'p'; parts: Inline[] }
  | { kind: 'ul' | 'ol'; items: Inline[][] }
  | { kind: 'table'; head: Inline[][]; rows: Inline[][][] }

export function parseInline(text: string): Inline[] {
  const out: Inline[] = []
  const re = /\*\*(.+?)\*\*/g
  let last = 0
  for (const m of text.matchAll(re)) {
    if (m.index > last) out.push({ text: text.slice(last, m.index), bold: false })
    out.push({ text: m[1], bold: true })
    last = m.index + m[0].length
  }
  if (last < text.length) out.push({ text: text.slice(last), bold: false })
  return out
}

const cells = (line: string) =>
  line
    .trim()
    .replace(/^\|/, '')
    .replace(/\|$/, '')
    .split('|')
    .map((c) => parseInline(c.trim()))

const isRule = (line: string) => /^\s*\|?\s*:?-{2,}:?\s*(\|\s*:?-{2,}:?\s*)*\|?\s*$/.test(line)

export function parseMd(text: string): Block[] {
  const lines = text.replace(/\r/g, '').split('\n')
  const out: Block[] = []
  let para: string[] = []
  const flush = () => {
    if (para.length) out.push({ kind: 'p', parts: parseInline(para.join(' ')) })
    para = []
  }
  for (let i = 0; i < lines.length; i++) {
    const line = lines[i]
    if (line.trim().startsWith('|') && i + 1 < lines.length && isRule(lines[i + 1])) {
      flush()
      const head = cells(line)
      const rows: Inline[][][] = []
      i += 2
      while (i < lines.length && lines[i].trim().startsWith('|')) rows.push(cells(lines[i++]))
      i--
      out.push({ kind: 'table', head, rows })
      continue
    }
    const ul = /^\s*[-*•]\s+(.*)$/.exec(line)
    const ol = /^\s*\d+[.、)]\s+(.*)$/.exec(line)
    if (ul || ol) {
      flush()
      const kind = ul ? 'ul' : 'ol'
      const prev = out[out.length - 1]
      const item = parseInline((ul ?? ol)![1])
      if (prev && prev.kind === kind) prev.items.push(item)
      else out.push({ kind, items: [item] })
      continue
    }
    if (!line.trim()) {
      flush()
      continue
    }
    para.push(line.replace(/^#+\s*/, ''))
  }
  flush()
  return out
}

// ---------- 条目 ----------

/** 按轮分组（ASK 开头）；没有 turn_id 的条目单独成组 */
export function groupTurns(entries: Entry[]): { turnId: string | null; entries: Entry[] }[] {
  const out: { turnId: string | null; entries: Entry[] }[] = []
  for (const e of entries) {
    const last = out[out.length - 1]
    if (last && last.turnId === e.turn_id && e.kind !== 'ASK') last.entries.push(e)
    else out.push({ turnId: e.turn_id, entries: [e] })
  }
  return out
}

/** 合并新条目（按 seq 去重、排序） */
export function mergeEntries(have: Entry[], more: Entry[]): Entry[] {
  if (!more.length) return have
  const by = new Map(have.map((e) => [e.seq, e]))
  for (const e of more) by.set(e.seq, e)
  return [...by.values()].sort((a, b) => a.seq - b.seq)
}

export interface CardData {
  card_id: string
  action: string
  display: Record<string, unknown>
  expires_at: string
}

export const cardOf = (e: Entry) => ((e.data.card as { data?: CardData } | undefined)?.data ?? null) as CardData | null

// ---------- 会话分组 ----------

const DAY = 86_400_000

/** 今天 / 最近 7 天 / 更早（按门店时区的日期） */
export function sessionGroup(iso: string, now: Date): 'today' | 'week' | 'older' {
  const day = (d: Date) => Math.floor((d.getTime() + 8 * 3_600_000) / DAY) // Asia/Shanghai，无夏令时
  const diff = day(now) - day(new Date(iso))
  return diff <= 0 ? 'today' : diff < 7 ? 'week' : 'older'
}

/** 模型费用：微元 → 元的文字 */
export const microYuan = (micro: number) => `¥${(micro / 1_000_000).toFixed(micro < 10_000_000 ? 3 : 2)}`

/** 数字带千分位；金额（分）→ 元 */
export const fenYuan = (fen: number) =>
  `¥${(fen / 100).toLocaleString('en-US', { minimumFractionDigits: 2, maximumFractionDigits: 2 })}`
