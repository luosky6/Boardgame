/** 找规则卡片的纯逻辑（S27f）：表单、核对、要保存的内容。不依赖 React，便于 node:test 直接测试。 */
import type { Schemas } from '../../api'

export type RuleSourceIn = Schemas['RuleSourceIn']

export interface SourceItem {
  url: string
  site: string
  kind: RuleSourceIn['kind']
  level: string
  name: string
  publisher: string
  language: string
  version: string | null
  license: string | null
  basis: string
  download: boolean
  saved_for: string[]
}
export interface SourceDisplay {
  game: string
  titles: { id: string; name: string; code: string }[]
  pick: number | null
  sources: SourceItem[]
}
export interface SourceRow {
  keep: boolean
  kind: RuleSourceIn['kind']
  name: string
  publisher: string
  language: string
  version: string
  license: string
  download: boolean
}
export interface SourceForm {
  title: string // 作品编号；空 = 还没选
  rows: SourceRow[]
}
/** 一个来源保存后的结果：成功，或失败原因 */
export type SourceResults = Record<string, { ok: boolean; error?: string }>

export const levelOf = (kind: string) => (kind === 'REPLY' ? 'B' : 'A')

export function initSources(d: SourceDisplay): SourceForm {
  return {
    title: d.pick === null ? '' : d.titles[d.pick].id,
    rows: d.sources.map((x) => ({
      keep: true,
      kind: x.kind,
      name: x.name,
      publisher: x.publisher,
      language: x.language,
      version: x.version ?? '',
      license: x.license ?? '',
      download: x.download
    }))
  }
}

export const lacksLicense = (r: SourceRow) => r.keep && !r.license.trim()
export const lacksText = (r: SourceRow) => r.keep && !(r.name.trim() && r.publisher.trim() && r.language.trim())

/** 要保存的来源；有没填完的、或一个都没留时返回 null。已经保存成功的不再提交 */
export function toSources(d: SourceDisplay, f: SourceForm, done: SourceResults = {}): RuleSourceIn[] | null {
  if (!f.title || f.rows.some((r) => lacksLicense(r) || lacksText(r))) return null
  const out: RuleSourceIn[] = []
  d.sources.forEach((x, i) => {
    const r = f.rows[i]
    if (!r.keep || done[x.url]?.ok) return
    out.push({
      title_id: f.title,
      url: x.url,
      kind: r.kind,
      name: r.name.trim(),
      publisher: r.publisher.trim(),
      language: r.language.trim(),
      version: r.version.trim() || null,
      license: r.license.trim(),
      basis: x.basis,
      download: r.download
    })
  })
  return out.length ? out : null
}
