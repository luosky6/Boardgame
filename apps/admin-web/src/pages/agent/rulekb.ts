/** 规则书建库卡片的纯逻辑（S24c）：表单、核对、要提交的内容。不依赖 React，便于 node:test 直接测试。 */
import type { Schemas } from '../../api'

export type RuleBuildIn = Schemas['RuleBuildIn']
type Kind = Schemas['RuleUpload']['kind']

export interface KbDoc {
  source_id?: string // 已保存的来源
  title_id?: string
  file_id?: string // 本会话上传的 PDF
  kind: Kind
  name: string
  language?: string
  pages?: number
  scanned?: number
  copy_limited?: boolean
  problem: string | null // NO_FILE / PASSWORD / BROKEN / TOO_LONG
}
export interface KbDisplay {
  game: string
  titles: { id: string; name: string; code: string; editions: { id: string; name: string; language: string }[] }[]
  pick: number | null
  docs: KbDoc[]
  max_micro: number
}
export interface KbRow {
  keep: boolean
  kind: Kind
  name: string
  publisher: string
  language: string
  version: string
  license: string
}
export interface KbForm {
  title: string
  edition: string
  copyOk: boolean
  rows: KbRow[]
}

/** 只有一个版本时替店长选好 */
export function pickTitle(d: KbDisplay, id: string): Pick<KbForm, 'title' | 'edition'> {
  const editions = d.titles.find((x) => x.id === id)?.editions ?? []
  return { title: id, edition: editions.length === 1 ? editions[0].id : '' }
}

export function initKb(d: KbDisplay): KbForm {
  return {
    ...pickTitle(d, d.pick === null ? '' : d.titles[d.pick].id),
    copyOk: false,
    rows: d.docs.map((x) => ({ keep: x.problem === null, kind: x.kind, name: x.name, publisher: '', language: x.language ?? '', version: '', license: '' }))
  }
}

/** 已保存的来源只在选中它所属的桌游时出现 */
export const shown = (x: KbDoc, f: KbForm) => !x.source_id || x.title_id === f.title
const used = (d: KbDisplay, f: KbForm) => d.docs.map((x, i) => ({ x, r: f.rows[i] })).filter(({ x, r }) => shown(x, f) && r.keep && x.problem === null)

export const lacksInfo = (x: KbDoc, r: KbRow) => !!x.file_id && !(r.name.trim() && r.publisher.trim() && r.language.trim() && r.license.trim())
export const needsCopyOk = (d: KbDisplay, f: KbForm) => used(d, f).some(({ x }) => x.copy_limited)
export const hasBook = (d: KbDisplay, f: KbForm) => used(d, f).some(({ x, r }) => (x.file_id ? r.kind : x.kind) === 'RULEBOOK')
export const scannedPages = (d: KbDisplay, f: KbForm) => used(d, f).reduce((n, { x }) => n + (x.scanned ?? 0), 0)

/** 要提交的内容；有没填完的返回 null */
export function toBuild(d: KbDisplay, f: KbForm): RuleBuildIn | null {
  const list = used(d, f)
  if (!f.title || !f.edition || !hasBook(d, f) || list.some(({ x, r }) => lacksInfo(x, r))) return null
  if (needsCopyOk(d, f) && !f.copyOk) return null
  return {
    title_id: f.title,
    edition_id: f.edition,
    copy_ok: needsCopyOk(d, f),
    docs: list.map(({ x, r }) =>
      x.source_id
        ? { source_id: x.source_id }
        : {
            file_id: x.file_id,
            upload: {
              kind: r.kind,
              name: r.name.trim(),
              publisher: r.publisher.trim(),
              language: r.language.trim(),
              version: r.version.trim() || null,
              license: r.license.trim()
            }
          }
    )
  }
}
