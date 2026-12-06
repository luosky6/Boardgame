import { Button, Text, View } from '@tarojs/components'
import { useDidHide, useDidShow } from '@tarojs/taro'
import { useRef, useState } from 'react'
import { nav, toast } from '@/adapters'
import Elapsed from '@/components/Elapsed'
import FloorMap from '@/components/FloorMap'
import HealthBadge from '@/components/HealthBadge'
import TabBar from '@/components/TabBar'
import WaitlistCard from '@/components/WaitlistCard'
import { useSession } from '@/hooks/useSession'
import { usePageView } from '@/hooks/usePageView'
import { CUSTOMER_TABS, ROUTES } from '@/routes'
import { errorText } from '@/services/api'
import { FLOOR_STATUS, gam, type Floor, type FloorTable } from '@/services/games'
import { homeOf, setMode } from '@/services/mode'
import { ses, type MySeat } from '@/services/ses'
import { clockOffset, clockText } from '@/services/timer'

const REFRESH_MS = 30_000

/**
 * C-01 首页（S10b）：在桌时的游玩中心卡片 → 门店卡片（营业状态、营业时间、空桌数）→ 实时地图 → 不在地图上的桌位。
 * 营业中时显示等位卡片（S12a）。不需要登录；地图只有桌位状态和桌上的桌游，不显示人（privacy.md）。显示时刷新，之后每 30 秒刷新。
 */
export default function C01Home() {
  usePageView('C-01')
  const { session } = useSession({ required: false })
  const [seat, setSeat] = useState<MySeat | null>(null)
  const [offset, setOffset] = useState(0)
  const [floor, setFloor] = useState<Floor>()
  const [error, setError] = useState('')
  const timer = useRef<ReturnType<typeof setInterval>>()

  const loadFloor = () =>
    gam
      .floor()
      .then((f) => {
        setFloor(f)
        setError('')
      })
      .catch((e) => setError(errorText(e)))

  useDidShow(() => {
    loadFloor()
    clearInterval(timer.current)
    timer.current = setInterval(loadFloor, REFRESH_MS)
    ses
      .myCurrent()
      .then((s) => {
        if (s) setOffset(clockOffset(s.server_time))
        setSeat(s)
      })
      .catch(() => setSeat(null))
  })
  useDidHide(() => clearInterval(timer.current))

  const showTable = (t: FloorTable) => {
    const games = t.status === 'BUSY' && t.games.length ? `，在玩：${t.games.join('、')}` : ''
    toast(`${t.code}（${t.capacity} 人桌）${FLOOR_STATUS[t.status]}${games}`)
  }
  const placed = new Set((floor?.elements ?? []).map((e) => e.ref_id as string | undefined).filter(Boolean))
  const rest = floor?.tables.filter((t) => !placed.has(t.id)) ?? []
  const store = floor?.store

  return (
    <View className='page'>
      <HealthBadge />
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
      {error && !floor && (
        <View className='card center'>
          <Text className='error'>{error}</Text>
        </View>
      )}
      {store && floor && (
        <View className='card'>
          <View className='row'>
            <Text className='card__title'>{store.name}</Text>
            <Text className={store.open_now ? '' : 'muted'}>{store.open_now ? '营业中' : '休息中'}</Text>
          </View>
          <View className='row'>
            <Text className='muted'>
              {store.open_today && store.opens_at && store.closes_at ? `今天 ${clockText(store.opens_at)}~${clockText(store.closes_at)}` : '今天不营业'}
            </Text>
            <Text>
              空桌 {floor.free} / {floor.total}
            </Text>
          </View>
        </View>
      )}
      {store?.open_now && <WaitlistCard loggedIn={!!session} />}
      {floor && floor.elements.length > 0 && (
        <View className='card'>
          <FloorMap floor={floor} onTable={showTable} />
        </View>
      )}
      {floor && rest.length > 0 && (
        <View className='card'>
          {floor.elements.length > 0 && <Text className='card__title'>其他桌位</Text>}
          {rest.map((t) => (
            <View key={t.id} className='row'>
              <Text>
                {t.code}
                {t.name ? ` ${t.name}` : ''} · {t.capacity} 人
              </Text>
              <Text className={t.status === 'FREE' ? '' : 'muted'}>
                {FLOOR_STATUS[t.status]}
                {t.status === 'BUSY' && t.games[0] ? ` · ${t.games[0]}` : ''}
              </Text>
            </View>
          ))}
        </View>
      )}
      <Button size='mini' onClick={() => nav.to(ROUTES.customer.C02Games)}>
        看看桌游库
      </Button>
      {session?.staff && (
        <Button
          size='mini'
          onClick={() => {
            setMode('staff')
            nav.reLaunch(homeOf('staff'))
          }}
        >
          切换到店员模式
        </Button>
      )}
      <TabBar tabs={CUSTOMER_TABS} current={ROUTES.customer.C01Home} />
    </View>
  )
}
