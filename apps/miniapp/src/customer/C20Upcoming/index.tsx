import { dictLabel } from '@boardgame/labels'
import { Image, Text, View } from '@tarojs/components'
import { useDidShow } from '@tarojs/taro'
import { useState } from 'react'
import { nav, toast, track } from '@/adapters'
import { useT } from '@/i18n'
import { ROUTES } from '@/routes'
import { errorText } from '@/services/api'
import { shipText } from '@/services/arrival'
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
  const { t } = useT()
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

  const toggle = async (it: TitleBrief) => {
    if (busy) return
    if (!(await loadSession().catch(() => null))) return nav.to(ROUTES.customer.C15Login)
    const on = !wished.has(it.id)
    setBusy(it.id)
    track.track('wishlist_toggle', { title_id: it.id, on })
    try {
      if (on) await gam.wish(it.id)
      else await gam.unwish(it.id)
      const next = new Set(wished)
      if (on) next.add(it.id)
      else next.delete(it.id)
      setWished(next)
      toast(on ? t('已加入想玩，到店上架时通知你') : t('已移出想玩清单'))
    } catch (e) {
      toast(errorText(e))
    } finally {
      setBusy('')
    }
  }

  const count = (k: Tab) => (items ?? []).filter((x) => k === 'ALL' || x.arrival_status === k).length
  const shown = (items ?? []).filter((x) => tab === 'ALL' || x.arrival_status === tab)
  const TABS: { k: Tab; label: string }[] = [
    { k: 'ALL', label: t('全部') },
    { k: 'CROWDFUNDING', label: dictLabel('gam.arrival_status', 'CROWDFUNDING') },
    { k: 'IN_TRANSIT', label: dictLabel('gam.arrival_status', 'IN_TRANSIT') }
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
      {!items && <View className='center muted'>{t('加载中…')}</View>}
      {items && shown.length === 0 && (
        <View className='card center muted'>
          <Text>{t('暂时没有即将到店的桌游')}</Text>
        </View>
      )}
      {shown.map((it) => {
        const on = wished.has(it.id)
        const transit = it.arrival_status === 'IN_TRANSIT'
        return (
          <View key={it.id} className='card c20-row' onClick={() => nav.to(`${ROUTES.customer.C03Game}?id=${it.id}`)}>
            {it.cover_url ? (
              <Image className='c20-row__cover' src={it.cover_url} mode='aspectFill' lazyLoad />
            ) : (
              <View className='c20-row__cover c20-row__cover--empty'>{it.name.slice(0, 1)}</View>
            )}
            <View className='c20-row__body'>
              <View className='c20-row__title'>
                <Text className={`c20-badge ${transit ? 'c20-badge--transit' : 'c20-badge--cf'}`}>{dictLabel('gam.arrival_status', it.arrival_status ?? 'CROWDFUNDING')}</Text>
                <Text className='c20-row__name'>{it.name}</Text>
              </View>
              <Text className='c20-row__ship'>{shipText(it)}</Text>
              <Text className='muted'>
                {players(it)} · {t('{{n}} 分钟', { n: it.duration_min })} · {stars(it.difficulty)}
              </Text>
            </View>
            <Text
              className={`c20-wish ${on ? 'c20-wish--on' : ''}`}
              onClick={(e) => {
                e.stopPropagation()
                toggle(it)
              }}
            >
              {on ? t('已想玩') : t('想玩')}
            </Text>
          </View>
        )
      })}
      {items && items.length > 0 && <View className='muted c20__note'>{t('加入想玩后，到店上架时会通知你。发货时间以出版方为准。')}</View>}
    </View>
  )
}
