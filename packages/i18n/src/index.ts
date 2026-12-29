/**
 * @boardgame/i18n：小程序与后台共用的多语言运行时（ADR 0012，S22）。中文原文即键，
 * 词典每条 '中文': ['English', '日本語']。不碰任何平台接口；持久化由各端绑定层负责
 * （后台 localStorage，小程序 @/adapters 的 storage）。
 * 共用词条和错误码译文在 ./terms、./errors，由各端启动时 addDict / addErrorDict 登记。
 */

export type Lang = 'zh' | 'en' | 'ja'
export const LANGS: readonly Lang[] = ['zh', 'en', 'ja']
export const DEFAULT_LANG: Lang = 'zh'
/** 语言名始终用各自语言书写 */
export const LANG_NAMES: Readonly<Record<Lang, string>> = { zh: '简体中文', en: 'English', ja: '日本語' } // i18n-exempt 语言名本身

/** 英文按数量选单复数：t('{{count}} 张桌', { count }) */
export interface Plural {
  one: string
  other: string
  /** 按哪个参数选单复数；默认先看 count，再看 n */
  by?: string
}
export type Entry = readonly [en: string | Plural, ja: string]
export type Dict = Readonly<Record<string, Entry>>

export type Params = { ctx?: string; count?: number } & Record<string, string | number | null | undefined>

export function normalizeLang(v: unknown): Lang {
  return v === 'en' || v === 'ja' || v === 'zh' ? v : DEFAULT_LANG
}

let current: Lang = DEFAULT_LANG
const listeners = new Set<() => void>()
const tables: Record<'en' | 'ja', Map<string, string | Plural>> = { en: new Map(), ja: new Map() }

/** 合并词典（同键以先登记的为准；译法冲突由 scripts/check-i18n.mjs 在 lint 时报出） */
export function addDict(...dicts: Dict[]): void {
  for (const d of dicts) {
    for (const k of Object.keys(d)) {
      const [en, ja] = d[k]
      if (!tables.en.has(k)) tables.en.set(k, en)
      if (!tables.ja.has(k)) tables.ja.set(k, ja)
    }
  }
}

export const getLang = (): Lang => current

export function setLang(lang: Lang): void {
  const next = normalizeLang(lang)
  if (next === current) return
  current = next
  listeners.forEach((fn) => fn())
}

/** 订阅语言变化（React 侧配合 useSyncExternalStore），返回取消订阅 */
export function subscribe(fn: () => void): () => void {
  listeners.add(fn)
  return () => {
    listeners.delete(fn)
  }
}

/** 模块级常量里的中文用它标记（原样返回），渲染时再 t(x) */
export const N_ = <T extends string>(s: T): T => s

export function interpolate(s: string, params?: Params): string {
  if (!params) return s
  return s.replace(/\{\{\s*(\w+)\s*\}\}/g, (m, name: string) => {
    const v = params[name]
    return v === undefined || v === null ? m : String(v)
  })
}

function pick(v: string | Plural, lang: Lang, params?: Params): string {
  if (typeof v === 'string') return v
  const pick1 = (k: string) => (typeof params?.[k] === 'number' ? (params[k] as number) : undefined)
  const n = (v.by ? pick1(v.by) : (pick1('count') ?? pick1('n'))) ?? 2
  return new Intl.PluralRules(lang).select(n) === 'one' ? v.one : v.other
}

/** 按指定语言翻译；中文或没有译文时返回中文原文 */
export function tl(lang: Lang, key: string, params?: Params): string {
  const ctx = params?.ctx
  if (lang !== 'zh') {
    const table = tables[lang]
    const v = (ctx ? table.get(`${key}|${ctx}`) : undefined) ?? table.get(key)
    if (v !== undefined && v !== '') return interpolate(pick(v, lang, params), params)
  }
  return interpolate(key, params)
}

/** 按当前语言翻译 */
export const t = (key: string, params?: Params): string => tl(current, key, params)

// ---------- 后端系统生成的中文文字 ----------

let patternCache: { lang: Lang; size: number; list: { re: RegExp; names: string[]; key: string }[] } | undefined

function patterns(lang: 'en' | 'ja') {
  const table = tables[lang]
  if (patternCache && patternCache.lang === lang && patternCache.size === table.size) return patternCache.list
  const list: { re: RegExp; names: string[]; key: string }[] = []
  for (const key of table.keys()) {
    if (!key.includes('{{') || key.includes('|')) continue
    if (/\}\}\s*\{\{/.test(key)) continue // 两个占位符紧挨着（如 '{{day}}{{rule}}'）会匹配任何文字，不作为后端模板句
    const names: string[] = []
    const src = key
      .split(/(\{\{\s*\w+\s*\}\})/)
      .map((part) => {
        const m = /^\{\{\s*(\w+)\s*\}\}$/.exec(part)
        if (m) {
          names.push(m[1])
          return '(.+?)'
        }
        return part.replace(/[.*+?^${}()|[\]\\]/g, '\\$&')
      })
      .join('')
    list.push({ re: new RegExp(`^${src}$`, 's'), names, key })
  }
  // 固定字越多越优先
  list.sort((a, b) => b.key.replace(/\{\{\w+\}\}/g, '').length - a.key.replace(/\{\{\w+\}\}/g, '').length)
  patternCache = { lang, size: table.size, list }
  return list
}

/**
 * 翻译后端按模板生成的中文文字（订单行、取消原因、流水说明等，S22）：
 * 先按整句查；再按带 {{占位}} 的模板句匹配（占位取中文原文里的值，值本身是词条时一并翻译）；都没有显示原文。
 * 新的后端文字优先返回「模板码 + 参数」由前端按码翻译，这里是旧数据和固定句的兜底。
 */
export function tt(text: string | null | undefined, lang: Lang = current): string {
  if (text === null || text === undefined || text === '' || lang === 'zh') return text ?? ''
  if (tables[lang].has(text)) return tl(lang, text)
  for (const p of patterns(lang)) {
    const m = p.re.exec(text)
    if (!m) continue
    const params: Params = {}
    p.names.forEach((name, i) => {
      const v = m[i + 1]
      params[name] = /^-?\d+$/.test(v) ? Number(v) : tables[lang].has(v) ? tl(lang, v) : v
    })
    return tl(lang, p.key, params)
  }
  return text
}

/** 当前语言下是否有这条译文（中文总是有） */
export function has(key: string, lang: Lang = current): boolean {
  return lang === 'zh' || tables[lang].has(key)
}

// ---------- 错误 ----------

const errorTables: Record<'en' | 'ja', Map<string, string>> = { en: new Map(), ja: new Map() }

/** 登记后端错误码译文（./errors） */
export function addErrorDict(d: Dict): void {
  for (const code of Object.keys(d)) {
    const [en, ja] = d[code]
    if (typeof en === 'string' && en) errorTables.en.set(code, en)
    if (ja) errorTables.ja.set(code, ja)
  }
}

/**
 * 数据库里存三种语言的名称（S28b 菜单、权限点；S28c 数据字典）：按当前语言取，英文 / 日文没填就显示中文。
 */
export function pickText(v: { zh: string; en?: string | null; ja?: string | null }, lang: Lang = current): string {
  return (lang === 'zh' ? v.zh : v[lang]?.trim()) || v.zh
}

/**
 * 后端 / 前端错误的显示文字（S22 spec §1）：中文界面用原文；其他语言先按错误码查译文，
 * 再看原文本身是不是前端词条（如"网络不可用，请稍后重试"），都没有就显示原文。
 */
export function translateError(code: string | undefined, message: string, lang: Lang = current, params?: Params | Record<string, unknown>): string {
  if (lang === 'zh') return message
  const byCode = code ? errorTables[lang].get(code) : undefined
  if (byCode) return interpolate(byCode, params as Params | undefined)
  if (has(message, lang)) return tl(lang, message)
  return message
}

// ---------- 格式化 ----------
/*
 * 按语言格式化金额和日期（S22 spec §3）。金额仍是整数"分"，按字符串换算，不经浮点；
 * 日期一律按 Asia/Shanghai 显示（硬性规则 3）。
 */

/** 分 → "12.50"（负数带负号） */
export function fenToYuanText(fen: number): string {
  const sign = fen < 0 ? '-' : ''
  const abs = Math.abs(Math.trunc(fen))
  return `${sign}${Math.floor(abs / 100)}.${String(abs % 100).padStart(2, '0')}`
}

/** 人民币符号：中文 ¥，英文 / 日文 CN¥（避免日文界面误读成日元） */
export const currencySymbol = (lang: Lang = getLang()): string => (lang === 'zh' ? '¥' : 'CN¥')

/** 分 → "¥12.50" / "CN¥12.50"；负数 "-¥12.50" */
export function formatFen(fen: number, lang: Lang = getLang()): string {
  const sym = currencySymbol(lang)
  return fen < 0 ? `-${sym}${fenToYuanText(-fen)}` : `${sym}${fenToYuanText(fen)}`
}

// ---------- 日期 ----------

/** 上海时区固定 UTC+8（无夏令时）。全仓库唯一的偏移定义（S23），其他地方一律引用它 */
export const SHANGHAI_OFFSET_MS = 8 * 3600 * 1000

/** 时间点（毫秒）→ 偏移到上海时区的 Date；用 getUTC* 读取即得上海的年月日时分 */
export function toShanghai(ms: number): Date {
  return new Date(ms + SHANGHAI_OFFSET_MS)
}

/** 上海时区的 'YYYY-MM-DD'（营业日、日期选择器用） */
export function shanghaiYmd(ms: number): string {
  return toShanghai(ms).toISOString().slice(0, 10)
}

const DAY_MS = 24 * 3600 * 1000

/** 切日时刻 'HH:MM[:SS]' → 毫秒 */
const cutoffMs = (cutoff: string): number => {
  const [h, m, s] = cutoff.split(':').map(Number)
  return ((h * 60 + m) * 60 + (s || 0)) * 1000
}

/** 某一时刻所属的营业日 'YYYY-MM-DD'：上海时间早于门店切日时刻，算前一天（和后端 str/domain.py 一致，S41） */
export function businessYmd(ms: number, cutoff: string): string {
  return shanghaiYmd(ms - cutoffMs(cutoff))
}

/** 距离下一次切日还有多少毫秒（大于 0） */
export function msToNextBusinessDay(ms: number, cutoff: string): number {
  const into = (ms + SHANGHAI_OFFSET_MS - cutoffMs(cutoff)) % DAY_MS
  return DAY_MS - into
}

export interface ShParts {
  year: number
  month: number // 1~12
  day: number
  hour: number
  minute: number
  /** 0 = 周日 */
  weekday: number
}

/** 时间点 → 上海时区的年月日时分（上海无夏令时，固定 UTC+8） */
export function shParts(input: string | number | Date): ShParts {
  const ms = typeof input === 'number' ? input : typeof input === 'string' ? Date.parse(input) : input.getTime()
  const d = toShanghai(ms)
  return {
    year: d.getUTCFullYear(),
    month: d.getUTCMonth() + 1,
    day: d.getUTCDate(),
    hour: d.getUTCHours(),
    minute: d.getUTCMinutes(),
    weekday: d.getUTCDay()
  }
}

/** "2026-12-15" 这类纯日期（营业日）按日历日处理，不做时区换算 */
function dateParts(input: string | number | Date): ShParts {
  if (typeof input === 'string' && /^\d{4}-\d{2}-\d{2}$/.test(input)) {
    const [y, m, d] = input.split('-').map(Number)
    return { year: y, month: m, day: d, hour: 0, minute: 0, weekday: new Date(Date.UTC(y, m - 1, d)).getUTCDay() }
  }
  return shParts(input)
}

const pad = (n: number) => String(n).padStart(2, '0')
const EN_MONTHS = ['Jan', 'Feb', 'Mar', 'Apr', 'May', 'Jun', 'Jul', 'Aug', 'Sep', 'Oct', 'Nov', 'Dec']
const WEEKDAYS: Record<Lang, readonly string[]> = {
  zh: ['周日', '周一', '周二', '周三', '周四', '周五', '周六'], // i18n-exempt 星期名按语言分表
  en: ['Sun', 'Mon', 'Tue', 'Wed', 'Thu', 'Fri', 'Sat'],
  ja: ['日', '月', '火', '水', '木', '金', '土'] // i18n-exempt 星期名按语言分表
}

/** 星期：周二 / Tue / 火（传 0~6 或时间点） */
export function fmtWeekday(input: number | string | Date, lang: Lang = getLang()): string {
  const w = typeof input === 'number' && input >= 0 && input <= 6 ? input : dateParts(input).weekday
  return WEEKDAYS[lang][w]
}

/** 月日：12月15日 / Dec 15 / 12月15日 */
export function fmtMonthDay(input: string | number | Date, lang: Lang = getLang()): string {
  const p = dateParts(input)
  return lang === 'en' ? `${EN_MONTHS[p.month - 1]} ${p.day}` : `${p.month}月${p.day}日` // i18n-exempt 日期格式按语言分支
}

/** 月日 + 星期：12月15日 周二 / Tue, Dec 15 / 12月15日(火) */
export function fmtDateWeek(input: string | number | Date, lang: Lang = getLang()): string {
  const md = fmtMonthDay(input, lang)
  const w = fmtWeekday(input, lang)
  return lang === 'en' ? `${w}, ${md}` : lang === 'ja' ? `${md}(${w})` : `${md} ${w}`
}

/** 年月：2026年12月 / Dec 2026 / 2026年12月 */
export function fmtYearMonth(year: number, month: number, lang: Lang = getLang()): string {
  return lang === 'en' ? `${EN_MONTHS[month - 1]} ${year}` : `${year}年${month}月` // i18n-exempt 日期格式按语言分支
}

/** 年月日：2026年12月15日 / Dec 15, 2026 / 2026年12月15日 */
export function fmtFullDate(input: string | number | Date, lang: Lang = getLang()): string {
  const p = dateParts(input)
  return lang === 'en' ? `${EN_MONTHS[p.month - 1]} ${p.day}, ${p.year}` : `${p.year}年${p.month}月${p.day}日` // i18n-exempt 日期格式按语言分支
}

/** 2026-12-15（各语言相同） */
export function fmtYmd(input: string | number | Date): string {
  const p = dateParts(input)
  return `${p.year}-${pad(p.month)}-${pad(p.day)}`
}

/** 14:30（24 小时制，各语言相同） */
export function fmtTime(input: string | number | Date): string {
  const p = shParts(input)
  return `${pad(p.hour)}:${pad(p.minute)}`
}

/** 月日 + 时分：12月15日 14:30 / Dec 15, 14:30 */
export function fmtDateTime(input: string | number | Date, lang: Lang = getLang()): string {
  return lang === 'en' ? `${fmtMonthDay(input, lang)}, ${fmtTime(input)}` : `${fmtMonthDay(input, lang)} ${fmtTime(input)}`
}

/** 2026-12-15 14:30（表格、导出用，各语言相同） */
export function fmtYmdHm(input: string | number | Date): string {
  return `${fmtYmd(input)} ${fmtTime(input)}`
}
