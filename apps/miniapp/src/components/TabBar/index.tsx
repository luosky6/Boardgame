import { Text, View } from '@tarojs/components'
import { useState } from 'react'
import { nav } from '@/adapters'
import Icon from '@/components/Icon'
import IdentityCodeSheet from '@/components/IdentityCodeSheet'
import { ROUTES, type TabItem } from '@/routes'
import { codeTabAction } from '@/services/identityCode'
import { useUnread } from '@/services/notices'
import { hasToken } from '@/services/session'
import './index.scss'

interface Props {
  tabs: TabItem[]
  current: string
}

/**
 * 自定义底部标签栏（顾客端、店员端各一套，S14a 带图标）。
 * 顾客端中间加凸起的"会员码"按钮，弹出会员码弹层；店员端"更多"上显示未读通知数（S8a）。
 */
export default function TabBar({ tabs, current }: Props) {
  const staff = tabs.some((t) => t.url === ROUTES.staff.S09More)
  const unread = useUnread(staff)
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
          {staff && tab.url === ROUTES.staff.S09More && unread > 0 && (
            <Text className='tab-bar__badge'>{unread > 99 ? '99+' : unread}</Text>
          )}
        </View>
        <Text className='tab-bar__text'>{tab.text}</Text>
      </View>
    )
  }

  const half = Math.ceil(tabs.length / 2)
  return (
    <View className='tab-bar'>
      {staff ? (
        tabs.map(item)
      ) : (
        <>
          {tabs.slice(0, half).map(item)}
          <View className='tab-bar__item tab-bar__code' onClick={openCode}>
            <View className='tab-bar__code-btn'>
              <Icon name='qr' size={52} />
            </View>
            <Text className='tab-bar__text tab-bar__code-text'>会员码</Text>
          </View>
          {tabs.slice(half).map(item)}
        </>
      )}
      {!staff && <IdentityCodeSheet open={codeOpen} onClose={() => setCodeOpen(false)} />}
    </View>
  )
}
