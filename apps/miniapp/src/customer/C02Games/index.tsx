import { Image, Input, Text, View } from '@tarojs/components'
import { useDidShow } from '@tarojs/taro'
import { useEffect, useState } from 'react'
import { layout, nav, scan, toast } from '@/adapters'
import '@/components/GameBlocks/index.scss'
import Icon from '@/components/Icon'
import TabBar from '@/components/TabBar'
import { CUSTOMER_TABS, ROUTES } from '@/routes'
import { errorText } from '@/services/api'
import { arrivedText, metricText, shipText, showcaseHeading } from '@/services/arrival'
import { library, players, stars, type LibraryHome, type TitleBrief } from '@/services/games'
import { usePageView } from '@/hooks/usePageView'
import './index.scss'

const QUICK_PLAYERS = [2, 3, 4]

function Cover({ t, className }: { t: TitleBrief; className: string }) {
  return t.cover_url ? (
    <Image className={className} src={t.cover_url} mode='aspectFill' lazyLoad />
  ) : (
    <View className={`${className} game-item__cover--empty`}>{t.name.slice(0, 1)}</View>
  )
}

/** 横向滑动的小卡片（即将到店、最新到店） */
function MiniCard({ t, badge, badgeClass, line }: { t: TitleBrief; badge: string; badgeClass: string; line: string }) {
  return (
    <View className='c02-mini' onClick={() => nav.to(`${ROUTES.customer.C03Game}?id=${t.id}`)}>
      <View className='c02-mini__art'>
        <Cover t={t} className='c02-mini__cover' />
        <Text className={`c02-badge ${badgeClass}`}>{badge}</Text>
      </View>
      <View className='c02-mini__body'>
        <Text className='c02-mini__name'>{t.name}</Text>
        <Text className='c02-mini__line'>{line}</Text>
      </View>
    </View>
  )
}

/**
 * C-02 桌游库首页（S16）：搜索与快捷筛选（进入"全部桌游"并带上条件）；即将到店、最新到店两段横向卡片；
 * 首页展示按店长设置的策略（游玩次数 / 人气 / 评分 / 手动）。没有数据的段整段不显示。不需要登录。
 * S14c 起的扫盒子码保留（只打开 C-03）。
 */
export default function C02Games() {
  usePageView('C-02')
  const [q, setQ] = useState('')
  const [home, setHome] = useState<LibraryHome>()

  useDidShow(() => {
    library
      .home()
      .then(setHome)
      .catch((e) => toast(errorText(e)))
  })

  // 电脑浏览器里用鼠标拖动两排横向卡片（手机、小程序直接划）
  useEffect(() => {
    if (!home) return
    const offs = ['#c02-upcoming', '#c02-new'].map((sel) => layout.dragScrollX(sel))
    return () => offs.forEach((off) => off())
  }, [home])

  const all = (extra = '') => nav.to(`${ROUTES.customer.C19AllGames}${extra}`)
  const search = () => all(q.trim() ? `?q=${encodeURIComponent(q.trim())}` : '')
  const scanBox = async () => {
    const res = await scan.scan().catch(() => null)
    if (!res?.value) return
    // 只打开页面（硬性规则 7）：盒子码是 /g/<令牌> 链接，取最后一段交给 C-03
    const tag = res.value.split('/g/').pop()?.split(/[?#]/)[0]
    if (tag) nav.to(`${ROUTES.customer.C03Game}?tag=${encodeURIComponent(tag)}&via=scan`)
  }

  const show = home?.showcase
  const heading = show ? showcaseHeading(show.strategy, show.window_days) : undefined

  return (
    <View className='page c02'>
      <View className='c02__search'>
        <Icon name='search' size={36} />
        <Input className='c02__input' placeholder='搜索名称' confirmType='search' value={q} onInput={(e) => setQ(e.detail.value)} onConfirm={search} />
        <View className='c02__scan' onClick={scanBox}>
          <Icon name='scan' size={40} />
        </View>
      </View>
      <View className='chips chips--scroll'>
        <Text className='chip' onClick={() => all('?filters=1')}>
          筛选 ▾
        </Text>
        {QUICK_PLAYERS.map((v) => (
          <Text key={v} className='chip' onClick={() => all(`?players=${v}`)}>
            {v} 人局
          </Text>
        ))}
      </View>

      {!home && <View className='center muted'>加载中…</View>}

      {home && home.upcoming.length > 0 && (
        <View className='c02-sec'>
          <View className='c02-sec__head'>
            <Text className='c02-sec__title'>即将到店</Text>
            <Text className='c02-sec__more' onClick={() => nav.to(ROUTES.customer.C20Upcoming)}>
              全部 {home.upcoming.length} 款 ›
            </Text>
          </View>
          <View id='c02-upcoming' className='c02-row'>
            {home.upcoming.map((t) => (
              <MiniCard
                key={t.id}
                t={t}
                badge={t.arrival_status === 'IN_TRANSIT' ? '在路上' : '众筹中'}
                badgeClass={t.arrival_status === 'IN_TRANSIT' ? 'c02-badge--transit' : 'c02-badge--cf'}
                line={shipText(t, true)}
              />
            ))}
          </View>
        </View>
      )}

      {home && home.new_arrivals.length > 0 && (
        <View className='c02-sec'>
          <View className='c02-sec__head'>
            <Text className='c02-sec__title'>最新到店</Text>
            <Text className='muted'>{home.new_arrivals.length} 款新到</Text>
          </View>
          <View id='c02-new' className='c02-row'>
            {home.new_arrivals.map((t) => (
              <MiniCard key={t.id} t={t} badge='新到' badgeClass='c02-badge--new' line={arrivedText(t)} />
            ))}
          </View>
        </View>
      )}

      {home && show && heading && (
        <View className='c02-sec'>
          <View className='c02-sec__head'>
            <View className='c02-sec__titles'>
              <Text className='c02-sec__title'>{show.items.length ? heading.title : '全部桌游'}</Text>
              {show.items.length > 0 && <Text className='muted c02-sec__sub'>{heading.sub}</Text>}
            </View>
            <Text className='c02-sec__more' onClick={() => all()}>
              全部 {home.total_titles} 款 ›
            </Text>
          </View>
          {show.items.length === 0 ? (
            <View className='card c02-all' onClick={() => all()}>
              <Text className='card__title'>浏览全部 {home.total_titles} 款桌游</Text>
              <Text className='muted'>
                {home.total_available} 款有在架 · 可按人数、难度、时长、机制筛选 ›
              </Text>
            </View>
          ) : (
            <View className='c02__grid'>
              {show.items.map((item) => {
                const t = item.title
                return (
                  <View key={t.id} className='game-item' onClick={() => nav.to(`${ROUTES.customer.C03Game}?id=${t.id}`)}>
                    <Cover t={t} className='game-item__cover' />
                    <Text className={`game-item__avail ${t.available_count > 0 ? '' : 'game-item__avail--none'}`}>
                      {t.available_count > 0 ? `${t.available_count} 盒可用` : '暂无可用'}
                    </Text>
                    <View className='game-item__body'>
                      <Text className='game-item__name'>
                        {t.name}
                        {t.kind === 'EXPANSION' ? '（扩展）' : ''}
                      </Text>
                      <Text className='muted c02-line'>
                        {players(t)} · {t.duration_min} 分钟
                      </Text>
                      <Text className='muted c02-line c02-stars'>{stars(t.difficulty)}</Text>
                      <Text className='c02-metric'>{metricText(item, show.strategy, show.window_days)}</Text>
                    </View>
                  </View>
                )
              })}
            </View>
          )}
        </View>
      )}
      <TabBar tabs={CUSTOMER_TABS} current={ROUTES.customer.C02Games} />
    </View>
  )
}
