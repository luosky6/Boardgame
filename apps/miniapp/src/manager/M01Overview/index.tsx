import { businessYmd } from '@boardgame/i18n'
import { dictLabel } from '@boardgame/labels'
import { Text, View } from '@tarojs/components'
import { useDidHide, useDidShow } from '@tarojs/taro'
import { useRef, useState } from 'react'
import { nav } from '@/adapters'
import { tt, useT } from '@/i18n'
import TabBar from '@/components/TabBar'
import { usePageView } from '@/hooks/usePageView'
import { useSession } from '@/hooks/useSession'
import { MANAGER_TABS, ROUTES } from '@/routes'
import { switchMode } from '@/services/mode'
import { errorText } from '@/services/api'
import { manager, type Live, type Overview } from '@/services/manager'
import { dayCutoff } from '@/services/businessDay'
import { shanghaiTime, tableCell } from '@/services/managerRule'
import { yuan } from '@/services/money'
import { ops, type ExceptionCase } from '@/services/ops'
import { rsv } from '@/services/rsv'
import './index.scss'

/**
 * M-01 今日总览（S20，定稿方案 A1）：今日经营收入、在店人数、开台、待结账；待处理异常；桌况格子；今日预约。
 * 数据都来自后台已有接口，金额只格式化不计算；没权限的块不显示。页面显示时每 30 秒刷新。
 */
export default function M01Overview() {
  usePageView('M-01')
  const { t } = useT()
  const { session } = useSession({ staff: true, manager: true })
  const [live, setLive] = useState<Live>()
  const [day, setDay] = useState<Overview['current']>()
  const [cases, setCases] = useState<ExceptionCase[]>()
  const [reserved, setReserved] = useState<number>()
  const [error, setError] = useState('')
  const timer = useRef<ReturnType<typeof setInterval>>()

  const load = () => {
    manager
      .live()
      .then(async (l) => {
        setLive(l)
        const today = businessYmd(Date.parse(l.server_time), await dayCutoff())
        setDay((await manager.overview(today)).current)
        setError('')
      })
      .catch((e) => setError(errorText(e)))
    ops.exceptions('open').then(setCases).catch(() => undefined)
    rsv
      .arrivals()
      .then((a) => setReserved(a.reservations.length))
      .catch(() => undefined)
  }
  useDidShow(() => {
    load()
    timer.current = setInterval(load, 30_000)
  })
  useDidHide(() => clearInterval(timer.current))

  const busy = live?.tables.filter((x) => x.state === 'BUSY' || x.state === 'CHECKOUT').length ?? 0
  const usable = live?.tables.filter((x) => x.state !== 'MAINTENANCE').length ?? 0
  const checkout = live?.by_state.CHECKOUT ?? 0

  return (
    <View className='page page--with-bar m01'>
      <View className='m01__head'>
        <Text className='m01__store'>{t('{{name}} · 店长模式', { name: session?.staff?.display_name ? tt(session.staff.display_name) : t('店长') })}</Text>
        <Text className='page__title'>{t('今日总览')}</Text>
      </View>
      {error && <View className='card error'>{error}</View>}

      <View className='m01-hero'>
        <View className='m01-hero__top'>
          <Text>{t('今日经营收入')}</Text>
          <Text>{live ? t('截至 {{time}}', { time: shanghaiTime(live.server_time) }) : ''}</Text>
        </View>
        <Text className='m01-hero__amount'>{day ? yuan(day.money.report.revenue_fen) : '—'}</Text>
        <View className='m01-hero__row'>
          <View className='m01-hero__cell'>
            <Text>{t('在店人数')}</Text>
            <Text className='m01-hero__v'>{live ? live.live_billing : '—'}</Text>
          </View>
          <View className='m01-hero__cell'>
            <Text>{t('开台')}</Text>
            <Text className='m01-hero__v'>{live ? `${busy} / ${usable}` : '—'}</Text>
          </View>
          <View className='m01-hero__cell'>
            <Text>{t('待结账')}</Text>
            <Text className='m01-hero__v'>{live ? checkout : '—'}</Text>
          </View>
        </View>
      </View>

      {cases && (
        <View className='card'>
          <View className='m01__card-head'>
            <Text className='sec__title'>{t('需要处理')}</Text>
            <Text className='m01__link' onClick={() => nav.to(`${ROUTES.staff.S08Messages}?tab=exceptions`)}>
              {t('异常')} {cases.length} ›
            </Text>
          </View>
          {cases.length === 0 && <Text className='muted'>{t('没有待处理的异常')}</Text>}
          {cases.slice(0, 3).map((c) => (
            <View key={c.id} className='m01-case' onClick={() => nav.to(`${ROUTES.staff.S08Messages}?tab=exceptions`)}>
              <Text className='tag tag--danger'>{dictLabel('ops.exception_type', c.type)}</Text>
              <Text className='m01-case__text'>
                {c.table_code ? `${c.table_code} · ` : ''}
                {c.amount_fen != null ? yuan(c.amount_fen) : t('待处理')}
              </Text>
            </View>
          ))}
        </View>
      )}

      {live && (
        <View className='card'>
          <View className='m01__card-head'>
            <Text className='sec__title'>{t('桌况')}</Text>
            <Text className='m01__link' onClick={() => switchMode('staff')}>
              {t('切到店员模式 ›')}
            </Text>
          </View>
          <View className='m01-tables'>
            {live.tables.map((tb) => {
              const cell = tableCell(tb.state, tb.players)
              return (
                <View key={tb.table_id} className={`m01-table m01-table--${cell.tone}`} onClick={() => switchMode('staff')}>
                  <Text className='m01-table__code'>{tb.code}</Text>
                  <Text className='m01-table__note'>{cell.note}</Text>
                </View>
              )
            })}
          </View>
        </View>
      )}

      <View className='card'>
        <View className='stats stats--2'>
        <View className='stats__cell' onClick={() => nav.to(ROUTES.staff.S10Reservations)}>
          <Text className='stats__k'>{t('今日预约')}</Text>
          <Text className='stats__v'>{t('{{n}} 组', { n: reserved ?? '—' })}</Text>
        </View>
        <View className='stats__cell'>
          <Text className='stats__k'>{t('今日到店人次')}</Text>
          <Text className='stats__v'>{day ? day.traffic.visits : '—'}</Text>
        </View>
        </View>
      </View>
      <TabBar tabs={MANAGER_TABS} current={ROUTES.manager.M01Overview} />
    </View>
  )
}
