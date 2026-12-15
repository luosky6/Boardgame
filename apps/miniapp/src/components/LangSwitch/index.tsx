import { Text, View } from '@tarojs/components'
import { useState } from 'react'
import Sheet from '@/components/Sheet'
import { changeLang, LANG_NAMES, LANGS, useT } from '@/i18n'
import './index.scss'

/**
 * 语言入口（S22 spec §2）：顾客「我的」、店员「更多」、店长「全部功能」、登录页共用。
 * 一行「语言 / Language」+ 当前语言名，点开底部弹层选择；选择后当前页面立即生效并保存在本机。
 * className / textClassName 传所在页面的行样式，与周围菜单行保持一致。
 */
export default function LangSwitch({ className = 'lang-switch', textClassName = 'lang-switch__text' }: { className?: string; textClassName?: string }) {
  const { t, lang } = useT()
  const [open, setOpen] = useState(false)
  return (
    <>
      <View className={className} onClick={() => setOpen(true)} data-testid='lang-switch'>
        <Text className={textClassName}>{lang === 'en' ? 'Language' : `${t('语言')} / Language`}</Text>
        <Text className='muted'>{LANG_NAMES[lang]} ›</Text>
      </View>
      <Sheet open={open} onClose={() => setOpen(false)} dim>
        <Text className='lang-switch__title'>{t('语言')}</Text>
        {LANGS.map((l) => (
          <View
            key={l}
            className={`lang-switch__option${l === lang ? ' is-active' : ''}`}
            onClick={() => {
              changeLang(l)
              setOpen(false)
            }}
          >
            <Text>{LANG_NAMES[l]}</Text>
            {l === lang && <Text>✓</Text>}
          </View>
        ))}
      </Sheet>
    </>
  )
}
