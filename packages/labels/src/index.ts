/**
 * 数据字典（S28c，ADR 0016）：状态、类型的名称和颜色，小程序和后台都从这里取，页面里不各写一份。
 *
 * - 内容在数据库里，店长可以改；取值顺序：接口最新结果 → 本机缓存 → 打包的内置默认值（defaults.gen.ts）；
 * - 网络和存储由各端注入（configureDicts），这里不碰平台接口；
 * - 图标、状态流转、筛选范围、按钮文案属于页面，不放字典。
 */
import { getLang, type Lang } from '@boardgame/i18n'
import { DEFAULTS } from './defaults.gen.ts'

export type DictType = keyof typeof DEFAULTS
export type DictColor = 'gray' | 'brand' | 'green' | 'orange' | 'red' | 'violet'

export interface DictItem {
  value: string
  label: string
  label_en: string | null
  label_ja: string | null
  color: string | null
  active: boolean
}
/** GET /plt/dicts 的内容 */
export interface DictsData {
  types: { code: string; items: DictItem[] }[]
}

const COLORS: readonly string[] = ['gray', 'brand', 'green', 'orange', 'red', 'violet']

type Table = Map<string, DictItem>
const builtin = new Map<string, Table>(
  Object.entries(DEFAULTS).map(([code, items]) => [
    code,
    new Map(items.map(([value, label, label_en, label_ja, color]) => [value, { value, label, label_en, label_ja, color, active: true }]))
  ])
)
let current = new Map<string, Table>()
let version = 0
const listeners = new Set<() => void>()

/** 订阅字典变化（React 侧配合 useSyncExternalStore 和 dictVersion），返回取消订阅 */
export function subscribeDicts(fn: () => void): () => void {
  listeners.add(fn)
  return () => {
    listeners.delete(fn)
  }
}
export const dictVersion = (): number => version

const isText = (v: unknown): v is string => typeof v === 'string' && v !== ''

/** 换成新的内容。缓存和接口的数据都先检查，形状不对的条目跳过（退回内置默认值）；整体不对返回 false */
export function setDicts(data: unknown): boolean {
  const types = (data as DictsData | null)?.types
  if (!Array.isArray(types)) return false
  const next = new Map<string, Table>()
  for (const t of types) {
    if (!isText(t?.code) || !Array.isArray(t.items)) continue
    next.set(t.code, new Map(t.items.filter((x) => isText(x?.value) && isText(x.label)).map((x) => [x.value, x])))
  }
  current = next
  version++
  listeners.forEach((fn) => fn())
  return true
}

const find = (type: DictType, value: string): DictItem | undefined => current.get(type)?.get(value) ?? builtin.get(type)?.get(value)

/** 名称：按当前语言；该语言没有时用中文；字典里没有的值显示键值本身，不留空白 */
export function dictLabel(type: DictType, value: string | null | undefined, lang: Lang = getLang()): string {
  if (value == null) return ''
  const x = find(type, value)
  if (!x) return value
  return (lang === 'en' ? x.label_en : lang === 'ja' ? x.label_ja : null) || x.label
}

/** 颜色（语义色）；没有颜色或不认识的按灰色 */
export function dictColor(type: DictType, value: string | null | undefined): DictColor {
  const c = value == null ? undefined : find(type, value)?.color
  return c && COLORS.includes(c) ? (c as DictColor) : 'gray'
}

/**
 * 下拉、筛选用的选项，按字典的顺序，不含停用的。
 * keep：旧记录现在的值，停用了也保留在选项里，编辑其他字段时不会丢。
 */
export function dictOptions<V extends string = string>(type: DictType, keep?: string | null): { value: V; label: string }[] {
  const table = current.get(type) ?? builtin.get(type)
  return [...(table?.values() ?? [])]
    .filter((x) => x.active || x.value === keep)
    .map((x) => ({ value: x.value as V, label: dictLabel(type, x.value) }))
}

export interface DictSource {
  fetch: () => Promise<unknown>
  /** 本机缓存；读不到返回空 */
  read: () => unknown
  write: (data: unknown) => void
}
let source: DictSource | undefined

/** 启动时调用一次：先用缓存，再取最新的 */
export function configureDicts(s: DictSource): Promise<void> {
  source = s
  try {
    setDicts(s.read())
  } catch {
    // 缓存坏了：用内置默认值
  }
  return refreshDicts()
}

/** 重新取一次（店长保存之后调用）。失败时保留现有内容，不影响页面使用 */
export async function refreshDicts(): Promise<void> {
  if (!source) return
  try {
    const data = await source.fetch()
    if (setDicts(data)) source.write(data)
  } catch {
    // 接口失败：继续用缓存或内置默认值
  }
}
export { ART_BACK, lessonBlocks, lessonLength, lessonParts, type Scene as LessonScene, type Block as LessonBlock, type Cell as LessonCell, type Line as LessonLine } from './lessonText.ts'
