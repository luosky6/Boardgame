import { Text, View } from '@tarojs/components'
import { useState } from 'react'
import { nav } from '@/adapters'
import Icon from '@/components/Icon'
import IdentityCodeSheet from '@/components/IdentityCodeSheet'
import { useT } from '@/i18n'
import { ROUTES, type TabItem } from '@/routes'
import { codeTabAction } from '@/services/identityCode'
import { scanAndOpen } from '@/services/scanOpen'
import { hasToken } from '@/services/session'
import './index.scss'

interface Props {
  tabs: TabItem[]
  current: string
}

/**
 * 自定义底部标签栏（顾客端、店员端各一套，S14a 带图标）。
 * 中间凸起按钮：顾客端是"会员码"（弹出会员码弹层），店员端和店长模式是"扫码"（只打开页面，S14h、S20）。
 * 未读通知数显示在店员页面右上角的消息铃铛上（MessageBell）。
 */
export default function TabBar({ tabs, current }: Props) {
  const { t } = useT()
  // 顾客端中间是会员码；店员端、店长模式中间是扫码
  const staff = !tabs.some((it) => it.url === ROUTES.customer.C01Home)
  const [codeOpen, setCodeOpen] = useState(false)

  const openCode = () => {
    // 未登录先去登录页，登录回来不自动弹出（S14a §5.1）
    if (codeTabAction(hasToken()) === 'login') nav.to(ROUTES.customer.C15Login)
    else setCodeOpen(true)
  }

  const item = (tab: TabItem) => {
    const active = tab.url === current
    return (
      <View
        key={tab.url}
        className={`tab-bar__item ${active ? 'tab-bar__item--active' : ''}`}
        onClick={() => !active && nav.switchTab(tab.url)}
      >
        <View className='tab-bar__icon'>
          <Icon name={tab.icon} size={44} />
        </View>
        <Text className='tab-bar__text'>{t(tab.text)}</Text>
      </View>
    )
  }

  const half = Math.ceil(tabs.length / 2)
  return (
    <View className='tab-bar'>
      {tabs.slice(0, half).map(item)}
      <View className='tab-bar__item tab-bar__code' onClick={staff ? () => scanAndOpen(true) : openCode}>
        <View className='tab-bar__code-btn'>
          <Icon name={staff ? 'scan' : 'qr'} size={52} />
        </View>
        <Text className='tab-bar__text tab-bar__code-text'>{staff ? t('扫码') : t('会员码')}</Text>
      </View>
      {tabs.slice(half).map(item)}
      {!staff && <IdentityCodeSheet open={codeOpen} onClose={() => setCodeOpen(false)} />}
    </View>
  )
}
