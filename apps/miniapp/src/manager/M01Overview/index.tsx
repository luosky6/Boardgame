import { Text, View } from '@tarojs/components'
import { useDidHide, useDidShow } from '@tarojs/taro'
import { useRef, useState } from 'react'
import { nav } from '@/adapters'
import TabBar from '@/components/TabBar'
import { usePageView } from '@/hooks/usePageView'
import { useSession } from '@/hooks/useSession'
import { MANAGER_TABS, ROUTES } from '@/routes'
import { switchMode } from '@/services/mode'
import { errorText } from '@/services/api'
import { manager, type Live, type Overview } from '@/services/manager'
import { shanghaiDay, shanghaiTime, tableCell } from '@/services/managerRule'
import { yuan } from '@/services/money'
import { EXCEPTION_TEXT, ops, type ExceptionCase } from '@/services/ops'
import { rsv } from '@/services/rsv'
import './index.scss'

/**
 * M-01 今日总览（S20，定稿方案 A1）：今日经营收入、在店人数、开台、待结账；待处理异常；桌况格子；今日预约。
 * 数据都来自后台已有接口，金额只格式化不计算；没权限的块不显示。页面显示时每 30 秒刷新。
 */
export default function M01Overview() {
  usePageView('M-01')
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
      .then((l) => {
        setLive(l)
        setError('')
        return manager.overview(shanghaiDay(l.server_time)).then((o) => setDay(o.current))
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

  const busy = live?.tables.filter((t) => t.state === 'BUSY' || t.state === 'CHECKOUT').length ?? 0
  const usable = live?.tables.filter((t) => t.state !== 'MAINTENANCE').length ?? 0
  const checkout = live?.by_state.CHECKOUT ?? 0

  return (
    <View className='page page--with-bar m01'>
      <View className='m01__head'>
        <Text className='m01__store'>{session?.staff?.display_name ?? '店长'} · 店长模式</Text>
        <Text className='page__title'>今日总览</Text>
      </View>
      {error && <View className='card error'>{error}</View>}

      <View className='m01-hero'>
        <View className='m01-hero__top'>
          <Text>今日经营收入</Text>
          <Text>{live ? `截至 ${shanghaiTime(live.server_time)}` : ''}</Text>
        </View>
        <Text className='m01-hero__amount'>{day ? yuan(day.money.report.revenue_fen) : '—'}</Text>
        <View className='m01-hero__row'>
          <View className='m01-hero__cell'>
            <Text>在店人数</Text>
            <Text className='m01-hero__v'>{live ? live.live_billing : '—'}</Text>
          </View>
          <View className='m01-hero__cell'>
            <Text>开台</Text>
            <Text className='m01-hero__v'>{live ? `${busy} / ${usable}` : '—'}</Text>
          </View>
          <View className='m01-hero__cell'>
            <Text>待结账</Text>
            <Text className='m01-hero__v'>{live ? checkout : '—'}</Text>
          </View>
        </View>
      </View>

      {cases && (
        <View className='card'>
          <View className='m01__card-head'>
            <Text className='sec__title'>需要处理</Text>
            <Text className='m01__link' onClick={() => nav.to(`${ROUTES.staff.S08Messages}?tab=exceptions`)}>
              异常 {cases.length} ›
            </Text>
          </View>
          {cases.length === 0 && <Text className='muted'>没有待处理的异常</Text>}
          {cases.slice(0, 3).map((c) => (
            <View key={c.id} className='m01-case' onClick={() => nav.to(`${ROUTES.staff.S08Messages}?tab=exceptions`)}>
              <Text className='tag tag--danger'>{EXCEPTION_TEXT[c.type] ?? c.type}</Text>
              <Text className='m01-case__text'>
                {c.table_code ? `${c.table_code} · ` : ''}
                {c.amount_fen != null ? yuan(c.amount_fen) : '待处理'}
              </Text>
            </View>
          ))}
        </View>
      )}

      {live && (
        <View className='card'>
          <View className='m01__card-head'>
            <Text className='sec__title'>桌况</Text>
            <Text className='m01__link' onClick={() => switchMode('staff')}>
              切到店员模式 ›
            </Text>
          </View>
          <View className='m01-tables'>
            {live.tables.map((t) => {
              const cell = tableCell(t.state, t.players)
              return (
                <View key={t.table_id} className={`m01-table m01-table--${cell.tone}`} onClick={() => switchMode('staff')}>
                  <Text className='m01-table__code'>{t.code}</Text>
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
          <Text className='stats__k'>今日预约</Text>
          <Text className='stats__v'>{reserved ?? '—'} 组</Text>
        </View>
        <View className='stats__cell'>
          <Text className='stats__k'>今日到店人次</Text>
          <Text className='stats__v'>{day ? day.traffic.visits : '—'}</Text>
        </View>
        </View>
      </View>
      <TabBar tabs={MANAGER_TABS} current={ROUTES.manager.M01Overview} />
    </View>
  )
}
