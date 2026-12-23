/** 规则库页面的纯逻辑（S29）：段落怎么称呼、怎么分页、先看哪一页签。不依赖 React，便于 node:test 直接测试。 */
import type { Schemas } from '../../api'

type Kb = Schemas['KbDetail']
type Section = Kb['sections'][number]
type Patch = Kb['patches'][number]

const HEAD = 24
export const isWhole = (kb: Pick<Kb, 'format'>) => kb.format === 'WHOLE'

/** 整本规则的段落多数没有标题，用正文开头代替 */
export function sectionName(s: Pick<Section, 'title' | 'text'>): string {
  if (s.title) return s.title
  const line = s.text.replace(/\s+/g, ' ').trim()
  return line.length > HEAD ? `${line.slice(0, HEAD)}…` : line
}

/** 单独显示的标题：正文开头已经写着就不再重复 */
export const extraTitle = (s: Pick<Section, 'title' | 'text'>) => (s.text.startsWith(s.title) ? '' : s.title)

export interface Page {
  key: string
  doc: string
  page: number
  ext: string | null
  rows: Section[]
}
/** 后端已按规则书顺序排好，相邻的同一页归到一起 */
export function byPage(rows: Section[]): Page[] {
  const out: Page[] = []
  for (const s of rows) {
    const last = out.at(-1)
    if (last && last.doc === s.doc && last.page === s.page && last.ext === s.ext) last.rows.push(s)
    else out.push({ key: s.code, doc: s.doc, page: s.page, ext: s.ext, rows: [s] })
  }
  return out
}

const BOOKS = ['RULEBOOK', 'GLOSSARY']
/** 规则书正文（含术语表）和官方补充（勘误、问答）分开核对；找不到种类的算正文 */
export function splitBooks(kb: Pick<Kb, 'sections' | 'sources'>): { book: Section[]; official: Section[] } {
  const kind = new Map(kb.sources.map((s) => [s.doc, s.kind]))
  const isBook = (s: Section) => BOOKS.includes(kind.get(s.doc) ?? 'RULEBOOK')
  return { book: kb.sections.filter(isBook), official: kb.sections.filter((s) => !isBook(s)) }
}

const waiting = (rows: Patch[]) => rows.filter((p) => p.status === 'PENDING').length
/** 易错点只处理没通过核对的；其余是本款说明，要逐条确认 */
export function splitNotes(kb: Pick<Kb, 'patches'>) {
  const pitfalls = kb.patches.filter((p) => p.kind === 'PITFALL')
  const notes = kb.patches.filter((p) => p.kind !== 'PITFALL')
  return { pitfalls, notes, pitfallsWaiting: waiting(pitfalls), notesWaiting: waiting(notes) }
}

/** 打开草稿时先看还没处理的内容，都处理完了才看测试题 */
export function firstTab(kb: Pick<Kb, 'format' | 'status' | 'patches' | 'figures'>): string {
  if (!isWhole(kb) || kb.status !== 'DRAFT') return 'tests'
  if (kb.figures.some((x) => !x.status)) return 'figures'
  const n = splitNotes(kb)
  return n.pitfallsWaiting ? 'pitfalls' : n.notesWaiting ? 'notes' : 'tests'
}
