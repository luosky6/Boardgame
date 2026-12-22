/**
 * 小程序多语言绑定（ADR 0012，S22）：启动时登记词典、经适配层存储恢复上次选择（app.lang），
 * 顾客 / 店员 / 店长三种模式共用。页面用 useT()；页面标题由 usePageView 按当前语言改写（pageTitles.ts）。
 */
import { addDict, addErrorDict, getLang, normalizeLang, setLang, subscribe, t, type Dict, type Lang } from '@boardgame/i18n'
import { dictVersion, subscribeDicts } from '@boardgame/labels'
import errors from '@boardgame/i18n/errors'
import terms from '@boardgame/i18n/terms'
import { useSyncExternalStore } from 'react'
import { storage } from '@/adapters'

export { LANG_NAMES, LANGS, N_, t, tt, fmtDateTime, fmtDateWeek, fmtFullDate, fmtMonthDay, fmtTime, fmtWeekday, fmtYearMonth, fmtYmd, fmtYmdHm, formatFen } from '@boardgame/i18n'
export type { Lang } from '@boardgame/i18n'

const KEY = 'app.lang'
const ctx = require.context('./locales', false, /\.ts$/)
addDict(terms, ...ctx.keys().map((k) => (ctx(k) as { default: Dict }).default))
addErrorDict(errors)
setLang(normalizeLang(storage.get<string>(KEY)))

/** 切换语言并保存在本机（刷新、重新打开后保持） */
export function changeLang(lang: Lang) {
  storage.set(KEY, lang)
  setLang(lang)
}

/** 当前语言（语言变化时重渲染） */
export const useLang = (): Lang => useSyncExternalStore(subscribe, getLang, getLang)

/** 组件里取 t：订阅语言和数据字典，切换语言、字典更新后立即重渲染 */
export function useT() {
  const lang = useLang()
  useSyncExternalStore(subscribeDicts, dictVersion, dictVersion)
  return { t, lang }
}
