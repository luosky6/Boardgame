import { Text, View } from '@tarojs/components'
import { nav } from '@/adapters'
import Icon from '@/components/Icon'
import type { IconName } from '@/components/Icon/paths'
import TabBar from '@/components/TabBar'
import { usePageView } from '@/hooks/usePageView'
import { useSession } from '@/hooks/useSession'
import { MANAGER_TABS, ROUTES } from '@/routes'
import { openAdmin, switchMode } from '@/services/mode'
import './index.scss'

interface Entry {
  text: string
  icon: IconName
  /** 小程序内页面 */
  url?: string
  /** 后台网页模块路径（标「电脑」） */
  admin?: string
}

/**
 * M-04 全部功能（S20，定稿方案 A3）：现场类进店员端已有页面；其余打开后台网页对应模块（标「电脑」，
 * 地图编辑、批量导入、对账导出等大表格操作在电脑上做）。切换到店员模式、顾客模式。
 */
const GROUPS: { title: string; items: Entry[] }[] = [
  {
    title: '现场',
    items: [
      { text: '消息与异常', icon: 'bell', url: ROUTES.staff.S08Messages },
      { text: '预约拼团', icon: 'calendar', url: ROUTES.staff.S10Reservations },
      { text: '租借', icon: 'book', url: ROUTES.staff.S15Rentals },
      { text: '积分核销', icon: 'star', url: ROUTES.staff.S17Redeem }
    ]
  },
  {
    title: '经营',
    items: [
      { text: '运营分析', icon: 'chart', admin: 'analytics' },
      { text: '财务对账', icon: 'coin', admin: 'finance' },
      { text: '数据质量', icon: 'check', admin: 'data-quality' },
      { text: '审计', icon: 'shield', admin: 'audit' }
    ]
  },
  {
    title: '会员与营销',
    items: [
      { text: '用户会员', icon: 'people', admin: 'members' },
      { text: '规则与优惠', icon: 'card', admin: 'rules' }
    ]
  },
  {
    title: '门店与管理',
    items: [
      { text: '门店桌位', icon: 'map', admin: 'store' },
      { text: '桌游库存', icon: 'box', admin: 'games' },
      { text: '员工', icon: 'user', admin: 'staff' },
      { text: '系统', icon: 'monitor', admin: 'system' }
    ]
  }
]

export default function M04More() {
  usePageView('M-04')
  const { session } = useSession({ staff: true, manager: true })
  const open = (e: Entry) => (e.url ? nav.to(e.url) : openAdmin(e.admin))

  return (
    <View className='page page--with-bar m04'>
      <View className='m04-me'>
        <Text className='id-hero__avatar'>{(session?.staff?.display_name ?? '店').slice(0, 1)}</Text>
        <View className='m04-me__body'>
          <Text className='list__title'>{session?.staff?.display_name ?? '店长'}</Text>
          <Text className='muted'>{session?.staff?.role_name ?? '店长'} · 店长模式</Text>
        </View>
      </View>
      {GROUPS.map((g) => (
        <View key={g.title} className='card'>
          <Text className='m04-group'>{g.title}</Text>
          <View className='m04-grid'>
            {g.items.map((e) => (
              <View key={e.text} className='m04-cell' onClick={() => open(e)}>
                <View className='m04-cell__icon'>
                  <Icon name={e.icon} size={40} />
                </View>
                <Text className='m04-cell__text'>{e.text}</Text>
                {e.admin && <Text className='m04-cell__pc'>电脑</Text>}
              </View>
            ))}
          </View>
        </View>
      ))}
      <View className='card'>
        <View className='list__row' onClick={() => switchMode('staff')}>
          <Icon name='hand' size={36} />
          <Text className='list__main'>切换到店员模式</Text>
          <Icon name='chev' size={28} />
        </View>
        <View className='list__row' onClick={() => switchMode('customer')}>
          <Icon name='user' size={36} />
          <Text className='list__main'>切换到顾客模式</Text>
          <Icon name='chev' size={28} />
        </View>
      </View>
      <Text className='muted m04-note'>标「电脑」的功能会打开后台网页，地图编辑、批量导入、对账导出建议在电脑上做。</Text>
      <TabBar tabs={MANAGER_TABS} current={ROUTES.manager.M04More} />
    </View>
  )
}
