import { dictLabel } from '@boardgame/labels'
import { Image, Input, Text, View } from '@tarojs/components'
import { useDidShow } from '@tarojs/taro'
import { useEffect, useRef, useState } from 'react'
import { layout, nav, scan } from '@/adapters'
import '@/components/GameBlocks/index.scss'
import Icon from '@/components/Icon'
import TabBar from '@/components/TabBar'
import { useT } from '@/i18n'
import { CUSTOMER_TABS, ROUTES } from '@/routes'
import { errorText } from '@/services/api'
import { arrivedText, metricText, shipText, showcaseHeading } from '@/services/arrival'
import { library, players, stars, type LibraryHome, type TitleBrief } from '@/services/games'
import { usePageView } from '@/hooks/usePageView'
import './index.scss'

const QUICK_PLAYERS = [2, 3, 4]

function Cover({ title, className }: { title: TitleBrief; className: string }) {
  const [broken, setBroken] = useState<string>()
  return title.cover_url && broken !== title.cover_url ? (
    <Image className={className} src={title.cover_url} mode='aspectFill' lazyLoad onError={() => setBroken(title.cover_url ?? undefined)} />
  ) : (
    <View className={`${className} game-item__cover--empty`}>{title.name.slice(0, 1)}</View>
  )
}

/** 横向滑动的小卡片（即将到店、最新到店） */
function MiniCard({ title, badge, badgeClass, line }: { title: TitleBrief; badge: string; badgeClass: string; line: string }) {
  return (
    <View className='c02-mini' onClick={() => nav.to(`${ROUTES.customer.C03Game}?id=${title.id}`)}>
      <View className='c02-mini__art'>
        <Cover title={title} className='c02-mini__cover' />
        <Text className={`c02-badge ${badgeClass}`}>{badge}</Text>
      </View>
      <View className='c02-mini__body'>
        <Text className='c02-mini__name'>{title.name}</Text>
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
  const { t } = useT()
  const [q, setQ] = useState('')
  const [home, setHome] = useState<LibraryHome>()

  const [failure, setFailure] = useState('')
  const latest = useRef(0)
  const load = async () => {
    const run = ++latest.current
    setFailure('')
    try {
      const data = await library.home()
      if (run === latest.current) setHome(data)
    } catch (e) {
      if (run === latest.current) {
        setHome(undefined)
        setFailure(errorText(e))
      }
    }
  }
  useDidShow(() => { void load() })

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
  const heading = show?.items.length ? showcaseHeading(show.strategy, show.window_days) : undefined
  const cards = show?.items.length
    ? show.items.map((item) => ({ title: item.title, metric: metricText(item, show.strategy, show.window_days) }))
    : (home?.available_titles ?? []).map((title) => ({ title, metric: '' }))

  return (
    <View className='page c02'>
      <View className='c02__search'>
        <Icon name='search' size={36} />
        <Input className='c02__input' placeholder={t('搜索名称')} confirmType='search' value={q} onInput={(e) => setQ(e.detail.value)} onConfirm={search} />
        <View className='c02__scan' onClick={scanBox}>
          <Icon name='scan' size={40} />
        </View>
      </View>
      <View className='chips chips--scroll'>
        <Text className='chip' onClick={() => all('?filters=1')}>
          {t('筛选 ▾')}
        </Text>
        {QUICK_PLAYERS.map((v) => (
          <Text key={v} className='chip' onClick={() => all(`?players=${v}`)}>
            {t('{{n}} 人局', { n: v })}
          </Text>
        ))}
      </View>

      {failure && (
        <View className='card center'>
          <Text className='error'>{failure}</Text>
          <View className='btn btn--soft' onClick={load}>{t('重试')}</View>
        </View>
      )}
      {!home && !failure && <View className='center muted'>{t('加载中…')}</View>}

      {home && home.upcoming.length > 0 && (
        <View className='c02-sec'>
          <View className='c02-sec__head'>
            <Text className='c02-sec__title'>{t('即将到店')}</Text>
            <Text className='c02-sec__more' onClick={() => nav.to(ROUTES.customer.C20Upcoming)}>
              {t('全部 {{n}} 款 ›', { n: home.upcoming.length })}
            </Text>
          </View>
          <View id='c02-upcoming' className='c02-row'>
            {home.upcoming.map((it) => (
              <MiniCard
                key={it.id}
                title={it}
                badge={dictLabel('gam.arrival_status', it.arrival_status === 'IN_TRANSIT' ? 'IN_TRANSIT' : 'CROWDFUNDING')}
                badgeClass={it.arrival_status === 'IN_TRANSIT' ? 'c02-badge--transit' : 'c02-badge--cf'}
                line={shipText(it, true)}
              />
            ))}
          </View>
        </View>
      )}

      {home && home.new_arrivals.length > 0 && (
        <View className='c02-sec'>
          <View className='c02-sec__head'>
            <Text className='c02-sec__title'>{t('最新到店')}</Text>
            <Text className='muted'>{t('{{n}} 款新到', { n: home.new_arrivals.length })}</Text>
          </View>
          <View id='c02-new' className='c02-row'>
            {home.new_arrivals.map((it) => (
              <MiniCard key={it.id} title={it} badge={t('新到')} badgeClass='c02-badge--new' line={arrivedText(it)} />
            ))}
          </View>
        </View>
      )}

      {home && (
        <View className='c02-sec'>
          <View className='c02-sec__head'>
            <View className='c02-sec__titles'>
              <Text className='c02-sec__title'>{heading?.title ?? t('在架桌游')}</Text>
              {heading && <Text className='muted c02-sec__sub'>{heading.sub}</Text>}
            </View>
            <Text className='c02-sec__more' onClick={() => all()}>
              {t('全部 {{n}} 款 ›', { n: home.total_titles })}
            </Text>
          </View>
          {cards.length === 0 ? (
            <View className='card c02-all' onClick={() => all()}>
              <Text className='muted'>{home.total_available ? t('浏览全部 {{n}} 款桌游', { n: home.total_titles }) : t('暂时没有在架')}</Text>
            </View>
          ) : (
            <View className='c02__grid'>
              {cards.map(({ title: ti, metric }) => {
                return (
                  <View key={ti.id} className='game-item' onClick={() => nav.to(`${ROUTES.customer.C03Game}?id=${ti.id}`)}>
                    <Cover title={ti} className='game-item__cover' />
                    <Text className={`game-item__avail ${ti.available_count > 0 ? '' : 'game-item__avail--none'}`}>
                      {ti.available_count > 0 ? t('{{n}} 盒可用', { n: ti.available_count }) : t('暂无可用')}
                    </Text>
                    <View className='game-item__body'>
                      <Text className='game-item__name'>
                        {ti.name}
                        {ti.kind === 'EXPANSION' ? t('（扩展）') : ''}
                      </Text>
                      <Text className='muted c02-line'>
                        {players(ti)} · {t('{{n}} 分钟', { n: ti.duration_min })}
                      </Text>
                      <Text className='muted c02-line c02-stars'>{stars(ti.difficulty)}</Text>
                      {!!metric && <Text className='c02-metric'>{metric}</Text>}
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
