import { Button, Text, View } from '@tarojs/components'
import { nav } from '@/adapters'
import HealthBadge from '@/components/HealthBadge'
import TabBar from '@/components/TabBar'
import { useSession } from '@/hooks/useSession'
import { ROUTES, STAFF_TABS } from '@/routes'
import { homeOf, setMode } from '@/services/mode'
import { scanAndOpen } from '@/services/scanOpen'

/** S-09 更多：扫一扫（后台登录、顾客身份码等）、预约与拼团管理（S7a、S7b）、消息中心、切换到顾客模式。 */
export default function S09More() {
  const { session, can } = useSession({ staff: true })
  return (
    <View className='page'>
      <View className='page__title'>
        <Text>更多</Text>
      </View>
      {session?.staff && (
        <View className='card'>
          <Text>
            {session.staff.display_name} · {session.staff.role_name}
          </Text>
          <View className='muted'>
            <Text>扫后台的登录二维码可以登录店长后台；扫顾客的身份码可以识别顾客。</Text>
          </View>
        </View>
      )}
      <View className='actions'>
        <Button type='primary' onClick={() => scanAndOpen(true)}>
          扫一扫
        </Button>
        {can('rsv.manage') && <Button onClick={() => nav.to(ROUTES.staff.S10Reservations)}>预约与拼团</Button>}
        <Button onClick={() => nav.to(ROUTES.staff.S08Messages)}>消息中心</Button>
        <Button
          onClick={() => {
            setMode('customer')
            nav.reLaunch(homeOf('customer'))
          }}
        >
          切换到顾客模式
        </Button>
      </View>
      <HealthBadge />
      <TabBar tabs={STAFF_TABS} current={ROUTES.staff.S09More} />
    </View>
  )
}
