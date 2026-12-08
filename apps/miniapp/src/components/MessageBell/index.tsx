import { Text, View } from '@tarojs/components'
import { nav } from '@/adapters'
import Icon from '@/components/Icon'
import { ROUTES } from '@/routes'
import { useUnread } from '@/services/notices'
import './index.scss'

/**
 * 店员端消息入口（S14h）：每个店员页面右上角固定一个铃铛，点进 S-08 消息中心；
 * 有未读通知时显示红色气泡和数量（S8a 通知未读接口 + 实时信号）。S-08 本身不挂。
 */
export default function MessageBell() {
  const unread = useUnread(true)
  return (
    <View className='msg-bell' onClick={() => nav.to(ROUTES.staff.S08Messages)}>
      <Icon name='bell' size={44} />
      {unread > 0 && <Text className='msg-bell__badge'>{unread > 99 ? '99+' : unread}</Text>}
    </View>
  )
}
