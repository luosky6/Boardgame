import { Text, View } from '@tarojs/components'
import { nav } from '@/adapters'
import { ROUTES, type TabItem } from '@/routes'
import { useUnread } from '@/services/notices'
import './index.scss'

interface Props {
  tabs: TabItem[]
  current: string
}

/** 自定义底部标签栏（顾客端、店员端各一套）。店员端"更多"上显示未读通知数（S8a）。 */
export default function TabBar({ tabs, current }: Props) {
  const staff = tabs.some((t) => t.url === ROUTES.staff.S09More)
  const unread = useUnread(staff)
  return (
    <View className='tab-bar'>
      {tabs.map((tab) => (
        <View
          key={tab.url}
          className={`tab-bar__item ${tab.url === current ? 'tab-bar__item--active' : ''}`}
          onClick={() => tab.url !== current && nav.switchTab(tab.url)}
        >
          <Text>{tab.text}</Text>
          {staff && tab.url === ROUTES.staff.S09More && unread > 0 && <Text className='tab-bar__badge'>{unread > 99 ? '99+' : unread}</Text>}
        </View>
      ))}
    </View>
  )
}
