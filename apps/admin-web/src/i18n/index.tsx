/**
 * 后台多语言绑定（ADR 0012，S22）：启动时登记词典、恢复上次选择（localStorage admin.lang），
 * LangProvider 按语言切换 TDesign 内置文案并以语言为 key 重建页面；LangSwitch 是顶栏 / 登录页的切换下拉。
 */
import {
  addDict,
  addErrorDict,
  getLang,
  LANG_NAMES,
  LANGS,
  normalizeLang,
  setLang,
  subscribe,
  t,
  type Dict,
  type Lang
} from '@boardgame/i18n'
import { dictVersion, subscribeDicts } from '@boardgame/labels'
import errors from '@boardgame/i18n/errors'
import terms from '@boardgame/i18n/terms'
import { Fragment, useEffect, useSyncExternalStore, type ReactNode } from 'react'
import { ConfigProvider, Dropdown } from 'tdesign-react'
import { TranslateIcon } from 'tdesign-icons-react'
import en_US from 'tdesign-react/es/locale/en_US'
import ja_JP from 'tdesign-react/es/locale/ja_JP'
import zh_CN from 'tdesign-react/es/locale/zh_CN'

export { N_, t, tt, fmtDateTime, fmtDateWeek, fmtFullDate, fmtMonthDay, fmtTime, fmtWeekday, fmtYearMonth, fmtYmd, fmtYmdHm, formatFen, pickText } from '@boardgame/i18n'
export type { Lang } from '@boardgame/i18n'

const KEY = 'admin.lang'
const locales = import.meta.glob<{ default: Dict }>('./locales/*.ts', { eager: true })
addDict(terms, ...Object.values(locales).map((m) => m.default))
addErrorDict(errors)
setLang(normalizeLang(localStorage.getItem(KEY)))

const HTML_LANG: Record<Lang, string> = { zh: 'zh-CN', en: 'en', ja: 'ja' }
const TD_LOCALE = { zh: zh_CN, en: en_US, ja: ja_JP }

export function changeLang(lang: Lang) {
  localStorage.setItem(KEY, lang)
  setLang(lang)
}

/** 当前语言（语言变化时重渲染） */
export const useLang = (): Lang => useSyncExternalStore(subscribe, getLang)

/** 组件里取 t：订阅语言和数据字典，切换语言、改了名称或颜色后立即重渲染 */
export function useT() {
  const lang = useLang()
  useSyncExternalStore(subscribeDicts, dictVersion)
  return { t, lang }
}

/** TDesign 内置文案跟随语言；以语言为 key 重建子树，没用 useT 的地方也会刷新 */
export function LangProvider({ children }: { children: ReactNode }) {
  const lang = useLang()
  useEffect(() => {
    document.documentElement.lang = HTML_LANG[lang]
    document.title = t('桌游店后台')
  }, [lang])
  return (
    <ConfigProvider globalConfig={TD_LOCALE[lang]}>
      <Fragment key={lang}>{children}</Fragment>
    </ConfigProvider>
  )
}

/** 语言切换下拉：地球图标 + 当前语言名（S22 spec §2） */
export function LangSwitch() {
  const lang = useLang()
  return (
    <Dropdown
      trigger='click'
      options={LANGS.map((l) => ({ content: LANG_NAMES[l], value: l, active: l === lang }))}
      onClick={(d) => changeLang(normalizeLang(d.value))}
    >
      <span className='app-lang' role='button' aria-label={t('语言')} data-testid='lang-switch'>
        <TranslateIcon />
        {LANG_NAMES[lang]}
      </span>
    </Dropdown>
  )
}
