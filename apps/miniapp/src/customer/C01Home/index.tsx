import { Text, View } from '@tarojs/components'
import { useDidHide, useDidShow } from '@tarojs/taro'
import { useRef, useState } from 'react'
import { nav, storage } from '@/adapters'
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
import { currentFloor, freeByFloor, parseView, roomOf, type MapElement, type MapView } from '@/services/floorMap'
import { FLOOR_STATUS, gam, type Floor, type FloorTable } from '@/services/games'
import { homeOf, isManager, setMode, switchMode } from '@/services/mode'
import { ses, type MySeat } from '@/services/ses'
import { clockOffset, clockText } from '@/services/timer'
import './index.scss'

const REFRESH_MS = 30_000
const VIEW_KEY = 'c01.mapView'

const STATUS_TAG: Record<FloorTable['status'], string> = { FREE: 'tag--success', BUSY: 'tag--brand', HELD: 'tag--warning', OFF: '' }
const STATUS_HINT: Record<FloorTable['status'], string> = {
  FREE: N_('到店后由店员开台；开台后用手机碰桌上的 NFC 或扫桌码，确认入桌才开始计时。'),
  BUSY: N_('这张桌正在使用。想一起玩可以找店员，或者看看别的空桌。'),
  HELD: N_('这张桌已为预约的客人预留。'),
  OFF: N_('这张桌暂停使用。')
}

/**
 * C-01 首页（S10b；S14c 定稿）：门店与营业时间 → 三格统计 → 立体 / 平面地图（全店 / 各楼层）→ 不在地图上的桌位；
 * 点桌弹出桌位卡；在桌时底部浮条显示计时，点开游玩中心。
 * 不需要登录；地图只有桌位状态和桌上的桌游，不显示人（privacy.md）。显示时刷新，之后每 30 秒刷新。
 */
export default function C01Home() {
  usePageView('C-01')
  const { t } = useT()
  const { session } = useSession({ required: false })
  const [seat, setSeat] = useState<MySeat | null>(null)
  const [offset, setOffset] = useState(0)
  const [floor, setFloor] = useState<Floor>()
  const [error, setError] = useState('')
  const [view, setViewState] = useState<MapView>(() => parseView(storage.get(VIEW_KEY)))
  const [level, setLevel] = useState<string>()
  const [picked, setPicked] = useState<FloorTable>()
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
  const held = floor?.tables.filter((x) => x.status === 'HELD').length ?? 0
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
          <View className='home__head'>
            <View>
              <Text className='muted'>
                {store.open_today && store.opens_at && store.closes_at
                  ? t('今天 {{from}} – {{to}} {{state}}', {
                      from: clockText(store.opens_at),
                      to: clockText(store.closes_at),
                      state: store.open_now ? t('营业中') : t('休息中')
                    })
                  : t('今天不营业')}
              </Text>
              <View className='home__name'>{store.name}</View>
            </View>
            {elements.length > 0 && (
              <View className='seg home__view'>
                {(['3d', 'flat'] as const).map((v) => (
                  <Text key={v} className={`seg__item ${view === v ? 'seg__item--active' : ''}`} onClick={() => setView(v)}>
                    {v === '3d' ? t('立体') : t('平面')}
                  </Text>
                ))}
              </View>
            )}
          </View>

          <View className='home__stats'>
            <View className='home__stat'>
              <Text className='muted'>{t('空桌')}</Text>
              <View>
                <Text className='home__num home__num--ok'>{floor.free}</Text>
                <Text className='home__unit'> / {floor.total}</Text>
              </View>
            </View>
            <View className='home__stat'>
              <Text className='muted'>{t('已预留')}</Text>
              <View>
                <Text className='home__num home__num--warn'>{held}</Text>
                <Text className='home__unit'> {t('桌')}</Text>
              </View>
            </View>
            <View className='home__stat'>
              <Text className='muted'>{t('桌游在架')}</Text>
              <View>
                <Text className='home__num home__num--brand'>{floor.copies_on_shelf}</Text>
                <Text className='home__unit'> {t('盒')}</Text>
              </View>
            </View>
          </View>
        </>
      )}

      {floor && elements.length > 0 && (
        <View className='home__map'>
          {multi && (
            <View className='home__floors'>
              <Text className={`home__floor ${shownLevel === 'all' ? 'home__floor--on' : ''}`} onClick={() => setLevel('all')}>
                <Text className='home__fcode'>{t('全店')}</Text>
              </Text>
              {floors.map((f) => (
                <Text key={f.code} className={`home__floor ${shownLevel === f.code ? 'home__floor--on' : ''}`} onClick={() => setLevel(f.code)}>
                  <Text className='home__fcode'>{f.code}</Text>
                  {f.name && tt(f.name) !== f.code ? <Text className='home__fname'> {tt(f.name)} </Text> : ' '}
                  <Text className='home__free'> {t('空 {{n}}', { n: free[f.code] ?? 0 })}</Text>
                </Text>
              ))}
            </View>
          )}
          <StoreMap3D floor={floor} level={shownLevel} tilt={view === '3d'} picked={picked?.id} onTable={setPicked} />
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
                {t(FLOOR_STATUS[x.status])}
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

      {seat && (
        <View className='home__playing' onClick={() => nav.to(ROUTES.customer.C06Play)}>
          <View className='home__dot' />
          <View className='home__playing-body'>
            <Text className='home__playing-sub'>
              {t('在桌 · {{code}} · {{time}} 开始', { code: seat.table_code, time: clockText(seat.started_at) })}
            </Text>
            <Elapsed startedAt={seat.started_at} offset={offset} />
          </View>
          <View className='home__playing-go'>
            <Text>{t('游玩中心')}</Text>
            <Icon name='chev' size={28} />
          </View>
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
              <Text className={`tag ${STATUS_TAG[picked.status]}`}>{t(FLOOR_STATUS[picked.status])}</Text>
            </View>
            {picked.status === 'BUSY' && picked.games.length > 0 && <Text>{t('在玩：{{games}}', { games: picked.games.join(t('、')) })}</Text>}
            <View className='note'>
              <Text>{t(STATUS_HINT[picked.status])}</Text>
            </View>
            <View className='home__sheet-actions'>
              <View className='btn btn--ghost' onClick={() => setPicked(undefined)}>
                {t('关闭')}
              </View>
              <View
                className='btn btn--primary'
                onClick={() => {
                  setPicked(undefined)
                  nav.to(ROUTES.customer.ReserveNew)
                }}
              >
                {t('预约这张桌')}
              </View>
            </View>
          </>
        )}
      </Sheet>

      <TabBar tabs={CUSTOMER_TABS} current={ROUTES.customer.C01Home} />
    </View>
  )
}
