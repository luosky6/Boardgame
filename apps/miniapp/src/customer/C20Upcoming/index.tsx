import { Image, Text, View } from '@tarojs/components'
import { useDidShow } from '@tarojs/taro'
import { useState } from 'react'
import { nav, toast, track } from '@/adapters'
import { ROUTES } from '@/routes'
import { errorText } from '@/services/api'
import { ARRIVAL_BADGE, shipText } from '@/services/arrival'
import { gam, library, players, stars, type TitleBrief } from '@/services/games'
import { loadSession } from '@/services/session'
import { usePageView } from '@/hooks/usePageView'
import './index.scss'

type Tab = 'ALL' | 'CROWDFUNDING' | 'IN_TRANSIT'

/**
 * 即将到店（S16，C-02 进入）：众筹中、在路上的作品；分段筛选；每行可以"想玩"（到店上架后沿用 S10b 的有货提醒）。
 * 不需要登录就能看；点想玩时没登录去登录页。
 */
export default function C20Upcoming() {
  usePageView('C-20')
  const [items, setItems] = useState<TitleBrief[]>()
  const [wished, setWished] = useState<Set<string>>(new Set())
  const [tab, setTab] = useState<Tab>('ALL')
  const [busy, setBusy] = useState('')

  useDidShow(() => {
    const run = async () => {
      const home = await library.home()
      setItems(home.upcoming)
      if (await loadSession().catch(() => null)) {
        const mine = await gam.wishlist().catch(() => [])
        setWished(new Set(mine.map((w) => w.title_id)))
      }
    }
    run().catch((e) => toast(errorText(e)))
  })

  const toggle = async (t: TitleBrief) => {
    if (busy) return
    if (!(await loadSession().catch(() => null))) return nav.to(ROUTES.customer.C15Login)
    const on = !wished.has(t.id)
    setBusy(t.id)
    track.track('wishlist_toggle', { title_id: t.id, on })
    try {
      if (on) await gam.wish(t.id)
      else await gam.unwish(t.id)
      const next = new Set(wished)
      if (on) next.add(t.id)
      else next.delete(t.id)
      setWished(next)
      toast(on ? '已加入想玩，到店上架时通知你' : '已移出想玩清单')
    } catch (e) {
      toast(errorText(e))
    } finally {
      setBusy('')
    }
  }

  const count = (k: Tab) => (items ?? []).filter((t) => k === 'ALL' || t.arrival_status === k).length
  const shown = (items ?? []).filter((t) => tab === 'ALL' || t.arrival_status === tab)
  const TABS: { k: Tab; label: string }[] = [
    { k: 'ALL', label: '全部' },
    { k: 'CROWDFUNDING', label: '众筹中' },
    { k: 'IN_TRANSIT', label: '在路上' }
  ]

  return (
    <View className='page c20'>
      <View className='c20__tabs'>
        {TABS.map((x) => (
          <Text key={x.k} className={`c20__tab ${tab === x.k ? 'c20__tab--on' : ''}`} onClick={() => setTab(x.k)}>
            {x.label} {count(x.k)}
          </Text>
        ))}
      </View>
      {!items && <View className='center muted'>加载中…</View>}
      {items && shown.length === 0 && (
        <View className='card center muted'>
          <Text>暂时没有即将到店的桌游</Text>
        </View>
      )}
      {shown.map((t) => {
        const on = wished.has(t.id)
        const transit = t.arrival_status === 'IN_TRANSIT'
        return (
          <View key={t.id} className='card c20-row' onClick={() => nav.to(`${ROUTES.customer.C03Game}?id=${t.id}`)}>
            {t.cover_url ? (
              <Image className='c20-row__cover' src={t.cover_url} mode='aspectFill' lazyLoad />
            ) : (
              <View className='c20-row__cover c20-row__cover--empty'>{t.name.slice(0, 1)}</View>
            )}
            <View className='c20-row__body'>
              <View className='c20-row__title'>
                <Text className={`c20-badge ${transit ? 'c20-badge--transit' : 'c20-badge--cf'}`}>{ARRIVAL_BADGE[t.arrival_status ?? 'CROWDFUNDING']}</Text>
                <Text className='c20-row__name'>{t.name}</Text>
              </View>
              <Text className={transit ? 'c20-row__ship c20-row__ship--transit' : 'c20-row__ship'}>{shipText(t)}</Text>
              <Text className='muted'>
                {players(t)} · {t.duration_min} 分钟 · {stars(t.difficulty)}
              </Text>
            </View>
            <Text
              className={`c20-wish ${on ? 'c20-wish--on' : ''}`}
              onClick={(e) => {
                e.stopPropagation()
                toggle(t)
              }}
            >
              {on ? '已想玩' : '想玩'}
            </Text>
          </View>
        )
      })}
      {items && items.length > 0 && <View className='muted c20__note'>加入想玩后，到店上架时会通知你。发货时间以出版方为准。</View>}
    </View>
  )
}
