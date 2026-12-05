import { Button, Text, View } from '@tarojs/components'
import { useDidShow } from '@tarojs/taro'
import { useEffect, useState } from 'react'
import { nav, toast } from '@/adapters'
import Elapsed from '@/components/Elapsed'
import { useSession } from '@/hooks/useSession'
import { ROUTES } from '@/routes'
import { errorText } from '@/services/api'
import { yuan } from '@/services/money'
import { ses, type MySeat } from '@/services/ses'
import { shop, type Charge } from '@/services/shop'
import { clockOffset, clockText } from '@/services/timer'

/**
 * C-06 游玩中心（基础版，S4 spec §4.9）：只显示本人的计时（R31），不显示费用和同桌其他人。
 * 没有结账入口，结账请到前台。S5c 加我的点单和点单入口；在桌桌游、呼叫服务在 S6 / S8 加入。
 */
export default function C06Play() {
  const { session } = useSession()
  const [seat, setSeat] = useState<MySeat | null>()
  const [offset, setOffset] = useState(0)
  const [charges, setCharges] = useState<Charge[]>([])

  const load = () =>
    Promise.all([ses.myCurrent(), shop.myCharges()])
      .then(([s, c]) => {
        if (s) setOffset(clockOffset(s.server_time))
        setSeat(s)
        setCharges(c)
      })
      .catch((e) => toast(errorText(e)))
  useDidShow(() => {
    if (session) load()
  })
  useEffect(() => {
    if (session) load()
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [session])

  if (!session || seat === undefined) return <View className='page muted'>加载中…</View>
  if (!seat)
    return (
      <View className='page'>
        <View className='card center'>
          <Text className='muted'>你当前没有在计时。到店后请店员登记，再扫桌上的二维码绑定。</Text>
        </View>
        <Button onClick={() => nav.reLaunch(ROUTES.customer.C01Home)}>返回首页</Button>
      </View>
    )
  return (
    <View className='page'>
      <View className='card center'>
        <Text className='muted'>
          {seat.table_code} · 访客编号 {seat.label}
        </Text>
        <View className='play-elapsed'>
          <Elapsed startedAt={seat.started_at} offset={offset} withSeconds />
        </View>
        <Text className='muted'>{clockText(seat.started_at)} 开始计时</Text>
      </View>
      <View className='card'>
        <Text className='card__title'>我的点单</Text>
        {charges.length === 0 && <Text className='muted'>还没有点单</Text>}
        {charges.map((c) => (
          <View key={c.id} className='row'>
            <Text>
              {c.name} ×{c.qty}
            </Text>
            <Text>{yuan(c.unit_price_fen * c.qty)}</Text>
          </View>
        ))}
        {charges.length > 0 && <Text className='muted'>结账时一起付；要取消请找店员</Text>}
        <Button type='primary' onClick={() => nav.to(ROUTES.customer.C09Order)}>
          点单
        </Button>
      </View>
      <View className='card center'>
        <Text>结账请到前台</Text>
      </View>
      <Button onClick={() => nav.reLaunch(ROUTES.customer.C01Home)}>返回首页</Button>
    </View>
  )
}
