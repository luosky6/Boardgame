import { Text, View } from '@tarojs/components'
import { useDidShow } from '@tarojs/taro'
import { useState } from 'react'
import { nav } from '@/adapters'
import Elapsed from '@/components/Elapsed'
import PlaceholderPage from '@/components/PlaceholderPage'
import { ROUTES } from '@/routes'
import { ses, type MySeat } from '@/services/ses'
import { clockOffset } from '@/services/timer'
import { usePageView } from '@/hooks/usePageView'

/** C-01 首页：在桌时顶部常驻"游玩中心"卡片（S4）；门店信息与地图在 S10 加入。 */
export default function C01Home() {
  usePageView('C-01')
  const [seat, setSeat] = useState<MySeat | null>(null)
  const [offset, setOffset] = useState(0)
  useDidShow(() => {
    ses
      .myCurrent()
      .then((s) => {
        if (s) setOffset(clockOffset(s.server_time))
        setSeat(s)
      })
      .catch(() => setSeat(null))
  })
  return (
    <PlaceholderPage mode='customer' pageId='C-01' title='首页' url={ROUTES.customer.C01Home}>
      {seat && (
        <View className='card' onClick={() => nav.to(ROUTES.customer.C06Play)}>
          <View className='row'>
            <Text className='card__title'>游玩中心</Text>
            <Elapsed startedAt={seat.started_at} offset={offset} />
          </View>
          <Text className='muted'>
            {seat.table_code} · {seat.label} · 点击查看
          </Text>
        </View>
      )}
    </PlaceholderPage>
  )
}
