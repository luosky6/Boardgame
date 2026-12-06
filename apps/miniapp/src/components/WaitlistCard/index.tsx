import { Button, Text, View } from '@tarojs/components'
import { useDidHide, useDidShow } from '@tarojs/taro'
import { useEffect, useRef, useState } from 'react'
import { nav, notify, toast } from '@/adapters'
import { ROUTES } from '@/routes'
import { errorText } from '@/services/api'
import { WAITLIST_STATUS, waitlist, type WaitlistSummary, type WaitlistTicket } from '@/services/rsv'
import { clockText } from '@/services/timer'

const REFRESH_MS = 15_000
const MAX_SIZE = 20

interface Props {
  loggedIn: boolean
}

/**
 * C-01 首页的等位卡片（S12a spec §4.2）：当前等位组数；取号（选人数）；我的号码、前面几组、取消。
 * 只显示数量，不显示别人的信息。页面显示时每 15 秒刷新。
 */
export default function WaitlistCard({ loggedIn }: Props) {
  const [sum, setSum] = useState<WaitlistSummary>()
  const [mine, setMine] = useState<WaitlistTicket | null>(null)
  const [picking, setPicking] = useState(false)
  const [size, setSize] = useState(2)
  const [busy, setBusy] = useState(false)
  const timer = useRef<ReturnType<typeof setInterval>>()

  const load = () => {
    waitlist
      .summary()
      .then(setSum)
      .catch(() => undefined)
    if (loggedIn)
      waitlist
        .mine()
        .then(setMine)
        .catch(() => undefined)
  }
  const start = () => {
    load()
    clearInterval(timer.current)
    timer.current = setInterval(load, REFRESH_MS)
  }
  const stop = () => clearInterval(timer.current)
  // 卡片可能在页面显示之后才挂载：挂载时也开始刷新
  useEffect(() => {
    start()
    return stop
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [loggedIn])
  useDidShow(start)
  useDidHide(stop)

  const run = async (fn: () => Promise<unknown>, done: string) => {
    setBusy(true)
    try {
      await fn()
      toast(done)
      setPicking(false)
      load()
    } catch (e) {
      toast(errorText(e))
    } finally {
      setBusy(false)
    }
  }

  const take = () =>
    run(async () => {
      await notify.requestSubscribe(['WAITLIST_CALLED', 'WAITLIST_ENDED']).catch(() => undefined)
      await waitlist.take(size)
    }, '已取号')

  if (!sum || (!sum.enabled && !mine)) return null

  return (
    <View className='card'>
      <View className='row'>
        <Text className='card__title'>等位</Text>
        <Text className='muted'>当前等位 {sum.waiting} 组</Text>
      </View>
      {mine ? (
        <View>
          <View className='row'>
            <Text className='page__title'>{mine.number} 号</Text>
            <Text className={mine.status === 'CALLED' ? 'error' : ''}>{WAITLIST_STATUS[mine.status]}</Text>
          </View>
          {mine.status === 'CALLED' ? (
            <Text className='error'>
              轮到你了，请到前台{mine.call_deadline_at ? `（${clockText(mine.call_deadline_at)} 前，超时过号）` : ''}
            </Text>
          ) : (
            <Text className='muted'>
              {mine.party_size} 人 · 前面还有 {mine.ahead} 组
            </Text>
          )}
          <View>
            <Button size='mini' disabled={busy || undefined} onClick={() => run(() => waitlist.cancel(mine.id), '已取消等位')}>
              取消等位
            </Button>
          </View>
        </View>
      ) : !loggedIn ? (
        <Button size='mini' onClick={() => nav.to(ROUTES.customer.C15Login)}>
          登录后取号
        </Button>
      ) : picking ? (
        <View>
          <View className='row'>
            <Text>人数</Text>
            <View className='row'>
              <Button size='mini' onClick={() => setSize(Math.max(1, size - 1))}>
                −
              </Button>
              <Text>{size}</Text>
              <Button size='mini' onClick={() => setSize(Math.min(MAX_SIZE, size + 1))}>
                +
              </Button>
            </View>
          </View>
          <View className='row'>
            <Button size='mini' type='primary' disabled={busy || undefined} onClick={take}>
              确认取号
            </Button>
            <Button size='mini' onClick={() => setPicking(false)}>
              返回
            </Button>
          </View>
        </View>
      ) : (
        <Button size='mini' type='primary' onClick={() => setPicking(true)}>
          取号排队
        </Button>
      )}
    </View>
  )
}
