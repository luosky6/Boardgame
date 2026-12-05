import { Text, View } from '@tarojs/components'
import { nav } from '@/adapters'
import type { TabItem } from '@/routes'
import './index.scss'

interface Props {
  tabs: TabItem[]
  current: string
}

/** 自定义底部标签栏（顾客端、店员端各一套） */
export default function TabBar({ tabs, current }: Props) {
  return (
    <View className='tab-bar'>
      {tabs.map((tab) => (
        <View
          key={tab.url}
          className={`tab-bar__item ${tab.url === current ? 'tab-bar__item--active' : ''}`}
          onClick={() => tab.url !== current && nav.switchTab(tab.url)}
        >
          <Text>{tab.text}</Text>
        </View>
      ))}
    </View>
  )
}
