import { Button, Text, View } from '@tarojs/components'
import { useDidShow } from '@tarojs/taro'
import { useState } from 'react'
import { nav, toast } from '@/adapters'
import Elapsed from '@/components/Elapsed'
import { useSession } from '@/hooks/useSession'
import { ROUTES } from '@/routes'
import { errorText } from '@/services/api'
import { ses, type MySeat } from '@/services/ses'
import { clockOffset, clockText } from '@/services/timer'

/**
 * C-06 游玩中心（基础版，S4 spec §4.9）：只显示本人的计时（R31），不显示费用和同桌其他人。
 * 没有结账入口，结账请到前台。在桌桌游、点单、呼叫服务在 S6 / S8 加入。
 */
export default function C06Play() {
  const { session } = useSession()
  const [seat, setSeat] = useState<MySeat | null>()
  const [offset, setOffset] = useState(0)

  useDidShow(() => {
    ses
      .myCurrent()
      .then((s) => {
        if (s) setOffset(clockOffset(s.server_time))
        setSeat(s)
      })
      .catch((e) => toast(errorText(e)))
  })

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
      <View className='card center'>
        <Text>结账请到前台</Text>
      </View>
      <Button onClick={() => nav.reLaunch(ROUTES.customer.C01Home)}>返回首页</Button>
    </View>
  )
}
