import { dictTag } from '@/services/dicts'
import { dictLabel } from '@boardgame/labels'
import { Text, View } from '@tarojs/components'
import { useDidHide, useDidShow } from '@tarojs/taro'
import { useEffect, useRef, useState } from 'react'
import { layout, nav, storage } from '@/adapters'
import Elapsed from '@/components/Elapsed'
import Icon from '@/components/Icon'
import Sheet from '@/components/Sheet'
import StoreMap3D, { StoreMapLegend } from '@/components/StoreMap3D'
import TabBar from '@/components/TabBar'
import { useSession } from '@/hooks/useSession'
import { usePageView } from '@/hooks/usePageView'
import { N_, tt, useT } from '@/i18n'
import { CUSTOMER_TABS, ROUTES } from '@/routes'
import { errorText } from '@/services/api'
import { askLift, basic, lastHome, shortcutsOf, type BasicHome } from '@/services/basic'
import { currentFloor, freeByFloor, parseView, roomOf, type MapElement, type MapView } from '@/services/floorMap'
import { gam, type Floor, type FloorTable } from '@/services/games'
import { homeOf, isManager, setMode, switchMode } from '@/services/mode'
import { assistantName } from '@/services/rules'
import { hasToken } from '@/services/session'
import { ses, type MySeat } from '@/services/ses'
import { clockOffset, clockText } from '@/services/timer'
import './index.scss'

const REFRESH_MS = 30_000
const VIEW_KEY = 'c01.mapView'
/** 图例连同上下间距的高度、店员 / 店长模式入口每行的高度（像素） */
const LEGEND_H = 40
const ENTRY_H = 32

const STATUS_HINT: Record<FloorTable['status'], string> = {
  FREE: N_('店员登记入桌时开始计时。扫桌码或碰 NFC 可绑定身份，绑定不影响计时。'),
  BUSY: N_('这张桌正在使用。想一起玩可以找店员，或者看看别的空桌。'),
  HELD: N_('这张桌已为预约的客人预留。'),
  OFF: N_('这张桌暂停使用。')
}

/**
 * C-01 首页（S10b；S26 方案 H）：店名与一行状态 → 楼层选择和立体 / 平面地图 → 不在地图上的桌位；
 * 底部浮着一张卡：第一行没入桌时是推荐的查询、在桌时是计时（点开游玩中心），下面是桌游助手输入框；点桌弹出桌位卡。
 * 不需要登录；地图只有桌位状态和桌上的桌游，不显示人（privacy.md）。显示时刷新，之后每 30 秒刷新。
 */
export default function C01Home() {
  usePageView('C-01')
  const { t } = useT()
  const { session } = useSession({ required: false })
  const [seat, setSeat] = useState<MySeat | null>(null)
  const [helper, setHelper] = useState<BasicHome | undefined>(lastHome)
  const [offset, setOffset] = useState(0)
  const [floor, setFloor] = useState<Floor>()
  const [error, setError] = useState('')
  const [view, setViewState] = useState<MapView>(() => parseView(storage.get(VIEW_KEY)))
  const [level, setLevel] = useState<string>()
  const [picked, setPicked] = useState<FloorTable>()
  const [below, setBelow] = useState<number>()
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
    // 助手单独取：取不到只是不显示入口
    basic.home().then(setHelper, () => undefined)
    if (!hasToken()) return setSeat(null)
    ses
      .myCurrent(true)
      .then((s) => {
        if (s) setOffset(clockOffset(s.server_time))
        setSeat(s)
      })
      .catch(() => setSeat(null))
  })
  useDidHide(() => clearInterval(timer.current))

  /** 打开助手。先量好输入框的位置，对话页的输入框从这里接着动（返回时再回到这里） */
  const openHelper = async (query?: string) => {
    const [box] = await layout.measure('.home__ask').catch(() => [])
    if (box) askLift.set({ bottom: layout.viewport().height - box.top - box.height, left: box.left, width: box.width })
    nav.to(ROUTES.customer.C23Rules + (query ? `?${query}` : ''))
  }

  const canAsk = !!helper && (helper.can_ask || helper.topics.length > 0)
  const entries = Number(!!session?.staff) + Number(isManager(session?.staff))
  // 地图撑到底部卡片上方：卡片高度随是否在桌变化，量出来再留图例和模式入口的位置
  useEffect(() => {
    if (!canAsk && !seat) return setBelow(undefined)
    layout
      .measure('.home__dock')
      .then(([dock]) => dock && setBelow(Math.round(layout.viewport().height - dock.top + LEGEND_H + entries * ENTRY_H)))
      .catch(() => undefined)
  }, [canAsk, seat, entries])

  const setView = (v: MapView) => {
    setViewState(v)
    storage.set(VIEW_KEY, v)
  }

  const elements = (floor?.elements ?? []) as unknown as MapElement[]
  const placed = new Set(elements.map((e) => e.ref_id).filter(Boolean))
  const rest = floor?.tables.filter((x) => !placed.has(x.id)) ?? []
  const store = floor?.store
  const floors = floor?.floors ?? []
  const multi = floors.length > 1
  // 多层时默认"全店"（各层分解叠放，总是立体）；点楼层看单层，单层可切立体 / 平面
  const shownLevel = multi && (level ?? 'all') === 'all' ? 'all' : currentFloor(floors, level)
  const free = floor ? freeByFloor(elements, floor.tables) : {}
  // 全店叠放只有立体，这时点 2D 打开第一个楼层的平面图
  const solid = shownLevel === 'all' || view === '3d'
  const toggleView = () => {
    if (shownLevel === 'all') setLevel(currentFloor(floors))
    setView(solid ? 'flat' : '3d')
  }
  const status = !store
    ? ''
    : !store.open_today || !store.opens_at || !store.closes_at
      ? t('今天不营业')
      : store.open_now
        ? t('营业至 {{time}}', { time: clockText(store.closes_at) })
        : Date.now() < Date.parse(store.opens_at)
          ? t('{{time}} 开始营业', { time: clockText(store.opens_at) })
          : t('今天已打烊')
  const where = picked && floor ? roomOf(elements, picked.id) : undefined
  const whereName = where && tt(floors.find((f) => f.code === where.floor)?.name)

  return (
    <View className='page home'>
      {error && !floor && (
        <View className='card center'>
          <Text className='error'>{error}</Text>
        </View>
      )}
      {store && floor && (
        <>
          <View className='home__name'>{store.name}</View>
          <View className='home__status'>
            <Text className={floor.free ? 'home__status-free' : ''}>
              {floor.free ? t('{{count}} 张空桌', { count: floor.free }) : t('暂时没有空桌')}
            </Text>
            <Text>{` · ${status}`}</Text>
          </View>
        </>
      )}

      {floor && elements.length > 0 && (
        <View className='home__map'>
          {multi && (
            <View className='home__floors'>
              {['all', ...floors.map((f) => f.code)].map((code) => (
                <View key={code} className={`home__floor ${shownLevel === code ? 'home__floor--on' : ''}`} onClick={() => setLevel(code)}>
                  <Text>{code === 'all' ? t('全店') : code}</Text>
                  {code !== 'all' && <Text className='home__free'>{t('空 {{n}}', { n: free[code] ?? 0 })}</Text>}
                </View>
              ))}
            </View>
          )}
          <StoreMap3D floor={floor} level={shownLevel} tilt={view === '3d'} picked={picked?.id} below={below} onTable={setPicked}>
            <View className='m3__ctl-btn home__view' onClick={toggleView}>
              <Text>{solid ? '2D' : '3D'}</Text>
            </View>
          </StoreMap3D>
          <StoreMapLegend />
        </View>
      )}

      {floor && rest.length > 0 && (
        <View className='card'>
          {elements.length > 0 && <Text className='card__title'>{t('其他桌位')}</Text>}
          {rest.map((x) => (
            <View key={x.id} className='row' onClick={() => setPicked(x)}>
              <Text>
                {x.code}
                {x.name ? ` ${x.name}` : ''} · {t('{{count}} 人', { count: x.capacity })}
              </Text>
              <Text className={x.status === 'FREE' ? '' : 'muted'}>
                {dictLabel('str.floor_status', x.status)}
                {x.status === 'BUSY' && x.games[0] ? ` · ${x.games[0]}` : ''}
              </Text>
            </View>
          ))}
        </View>
      )}

      {session?.staff && (
        <View
          className='home__staff muted'
          onClick={() => {
            setMode('staff')
            nav.reLaunch(homeOf('staff'))
          }}
        >
          <Text>{t('切换到店员模式 ›')}</Text>
        </View>
      )}
      {isManager(session?.staff) && (
        <View className='home__staff muted' onClick={() => switchMode('manager')}>
          <Text>{t('切换到店长模式 ›')}</Text>
        </View>
      )}

      {(seat || canAsk) && (
        <View className={`home__dock ${seat ? 'home__dock--seated' : ''}`}>
          {seat && (
            <View className='home__playing' onClick={() => nav.to(ROUTES.customer.C06Play)}>
              <View className='home__dot' />
              <Elapsed className='home__elapsed' startedAt={seat.started_at} offset={offset} />
              <Text className='home__playing-sub'>{t('在桌 {{code}}', { code: seat.table_code })}</Text>
              <Text className='home__playing-go'>{t('游玩中心')}</Text>
              <Icon name='chev' size={28} />
            </View>
          )}
          {/* 没入桌时卡片第一行是推荐的查询；在桌时这一行是计时 */}
          {!seat && helper && canAsk && (
            <View className='chips home__quick'>
              {shortcutsOf(helper).map((x) => (
                <Text key={x.topic} className='chip' onClick={() => openHelper(`topic=${x.topic}`)}>
                  {t(x.text)}
                </Text>
              ))}
            </View>
          )}
          {helper && canAsk && (
            <View className='home__ask' onClick={() => openHelper()}>
              <Text className='home__ask-text'>
                {helper.can_ask ? t('向{{name}}询问规则', { name: assistantName(helper.assistant_name) }) : t('想玩什么，或有什么想问')}
              </Text>
              <View className='home__ask-go'>
                <Icon name='send' size={36} />
              </View>
            </View>
          )}
        </View>
      )}

      <Sheet open={!!picked} onClose={() => setPicked(undefined)}>
        {picked && (
          <>
            <View className='row'>
              <View>
                <View className='home__sheet-title'>
                  {picked.short_code}
                  {picked.name ? ` · ${picked.name}` : ''} · {t('{{count}} 人桌', { count: picked.capacity })}
                </View>
                {where && (
                  <Text className='muted'>
                    {where.floor}
                    {whereName ? ` ${whereName}` : ''}
                    {where.room ? ` · ${where.room}` : ''}
                  </Text>
                )}
              </View>
              <Text className={dictTag('str.floor_status', picked.status)}>{dictLabel('str.floor_status', picked.status)}</Text>
            </View>
            {picked.status === 'BUSY' && picked.games.length > 0 && <Text>{t('在玩：{{games}}', { games: picked.games.join(t('、')) })}</Text>}
            <View className='note'>
              <Text>{t(STATUS_HINT[picked.status])}{t('店员会按人数安排桌位。')}</Text>
            </View>
            <View className='home__sheet-actions'>
              <View className='btn btn--ghost' onClick={() => setPicked(undefined)}>
                {t('关闭')}
              </View>
              {helper?.topics.includes('PRICES') && (
                <View
                  className='btn btn--soft'
                  onClick={() => {
                    setPicked(undefined)
                    openHelper('topic=PRICES')
                  }}
                >
                  {t('怎么收费')}
                </View>
              )}
              <View
                className='btn btn--primary'
                onClick={() => {
                  setPicked(undefined)
                  nav.to(ROUTES.customer.ReserveNew)
                }}
              >
                {t('预约到店')}
              </View>
            </View>
          </>
        )}
      </Sheet>

      <TabBar tabs={CUSTOMER_TABS} current={ROUTES.customer.C01Home} />
    </View>
  )
}
