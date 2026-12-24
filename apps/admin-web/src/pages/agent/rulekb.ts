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
/** 店里登记的扩展版本 */
export interface KbExpansion {
  id: string
  title_id: string
  name: string
  edition: string
  language: string
}
export interface KbDisplay {
  game: string
  titles: {
    id: string
    name: string
    code: string
    editions: { id: string; name: string; language: string }[]
    expansions?: KbExpansion[] // S29 之前出的卡片没有
  }[]
  pick: number | null
  docs: KbDoc[]
  max_micro: number
  pictures?: [number, number] // 占整页百分之几到几的图片会列出来核对；S29 T10 之前出的卡片没有
}
export interface KbRow {
  keep: boolean
  kind: Kind
  name: string
  publisher: string
  language: string
  version: string
  license: string
  ext: string // 属于哪个扩展：'' = 基础版，扩展版本 ID，或 OTHER_EXT（店里没有登记，填名称）
  extName: string
}
export const OTHER_EXT = 'OTHER'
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

const expansions = (d: KbDisplay, title: string) => d.titles.find((x) => x.id === title)?.expansions ?? []
/** 这份资料可选的扩展：扩展自己保存过的来源只能选那个扩展，不能当基础版用 */
export function extOptions(d: KbDisplay, title: string, x: KbDoc): { base: boolean; list: KbExpansion[] } {
  const all = expansions(d, title)
  const own = !!x.source_id && x.title_id !== title
  return { base: !own, list: own ? all.filter((e) => e.title_id === x.title_id) : all }
}
const firstExt = (d: KbDisplay, title: string, x: KbDoc) => {
  const o = extOptions(d, title, x)
  return o.base ? '' : (o.list[0]?.id ?? '')
}

/** 换桌游：扩展跟着桌游走，重新选 */
export const chooseTitle = (d: KbDisplay, f: KbForm, id: string): KbForm => ({
  ...f,
  ...pickTitle(d, id),
  rows: f.rows.map((r, i) => ({ ...r, ext: firstExt(d, id, d.docs[i]), extName: '' }))
})

export function initKb(d: KbDisplay): KbForm {
  const rows = d.docs.map((x) => ({
    keep: x.problem === null,
    kind: x.kind,
    name: x.name,
    publisher: '',
    language: x.language ?? '',
    version: '',
    license: '',
    ext: '',
    extName: ''
  }))
  return chooseTitle(d, { title: '', edition: '', copyOk: false, rows }, d.pick === null ? '' : d.titles[d.pick].id)
}

/** 已保存的来源只在选中它所属的桌游（或它的基础桌游）时出现 */
export const shown = (d: KbDisplay, x: KbDoc, f: KbForm) =>
  !x.source_id || x.title_id === f.title || expansions(d, f.title).some((e) => e.title_id === x.title_id)
const used = (d: KbDisplay, f: KbForm) => d.docs.map((x, i) => ({ x, r: f.rows[i] })).filter(({ x, r }) => shown(d, x, f) && r.keep && x.problem === null)

export const lacksInfo = (x: KbDoc, r: KbRow) => !!x.file_id && !(r.name.trim() && r.publisher.trim() && r.language.trim() && r.license.trim())
export const needsCopyOk = (d: KbDisplay, f: KbForm) => used(d, f).some(({ x }) => x.copy_limited)
export const lacksExt = (r: KbRow) => r.ext === OTHER_EXT && !r.extName.trim()
/** 至少一份基础版的规则书；只有扩展的规则书不行 */
export const hasBook = (d: KbDisplay, f: KbForm) => used(d, f).some(({ x, r }) => !r.ext && (x.file_id ? r.kind : x.kind) === 'RULEBOOK')
const expansion = (r: KbRow) => (r.ext ? { expansion: r.ext === OTHER_EXT ? { name: r.extName.trim() } : { edition_id: r.ext } } : {})
export const scannedPages = (d: KbDisplay, f: KbForm) => used(d, f).reduce((n, { x }) => n + (x.scanned ?? 0), 0)

/** 要提交的内容；有没填完的返回 null */
export function toBuild(d: KbDisplay, f: KbForm): RuleBuildIn | null {
  const list = used(d, f)
  if (!f.title || !f.edition || !hasBook(d, f) || list.some(({ x, r }) => lacksInfo(x, r) || lacksExt(r))) return null
  if (needsCopyOk(d, f) && !f.copyOk) return null
  return {
    title_id: f.title,
    edition_id: f.edition,
    copy_ok: needsCopyOk(d, f),
    docs: list.map(({ x, r }) =>
      x.source_id
        ? { source_id: x.source_id, ...expansion(r) }
        : {
            file_id: x.file_id,
            ...expansion(r),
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
