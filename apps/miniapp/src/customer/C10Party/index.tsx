import { Text, View } from '@tarojs/components'
import { useDidShow } from '@tarojs/taro'
import { useCallback, useState } from 'react'
import { confirm, nav, toast } from '@/adapters'
import PartyCard from '@/components/PartyCard'
import TabBar from '@/components/TabBar'
import { useSession } from '@/hooks/useSession'
import { fmtMonthDay, tt, useT } from '@/i18n'
import { CUSTOMER_TABS, ROUTES } from '@/routes'
import { errorText } from '@/services/api'
import { yuan } from '@/services/money'
import { dayOf, minutesText, slotText } from '@/services/reserveTime'
import {
  ACTIVE,
  RSV_STATUS,
  party as partyApi,
  rsv,
  type LobbyFilter,
  type Party,
  type Reservation,
  type RsvSettings
} from '@/services/rsv'
import { usePageView } from '@/hooks/usePageView'
import './index.scss'

type Tab = 'reserve' | 'party'

const RSV_TONE: Partial<Record<Reservation['status'], string>> = { CONFIRMED: 'tag--success', PENDING: 'tag--warning' }

/**
 * C-10 组局：预约分页（S7a）——我的预约（修改、取消、去付押金），新建 / 修改进 ReserveNew 整页；
 * 拼团分页（S7b）——组局大厅（按日期、新手友好、有空位筛选）、我的拼团；右下角"发起拼团"进 PartyNew 整页（S14c）。点卡片进详情。
 */
export default function C10Party() {
  usePageView('C-10')
  const { t } = useT()
  const { session } = useSession()
  const [tab, setTab] = useState<Tab>('reserve')
  const [settings, setSettings] = useState<RsvSettings>()
  const [mine, setMine] = useState<Reservation[]>([])
  const [busy, setBusy] = useState(false)
  const [lobby, setLobby] = useState<Party[]>([])
  const [myParties, setMyParties] = useState<Party[]>([])
  const [filter, setFilter] = useState<LobbyFilter>({})

  const load = useCallback(async () => {
    try {
      const [s, m] = await Promise.all([rsv.settings(), rsv.mine()])
      setSettings(s)
      setMine(m)
    } catch (e) {
      toast(errorText(e))
    }
  }, [])
  const loadParties = useCallback(async (f: LobbyFilter) => {
    try {
      const [l, m] = await Promise.all([partyApi.lobby(f), partyApi.mine()])
      setLobby(l)
      setMyParties(m)
    } catch (e) {
      toast(errorText(e))
    }
  }, [])
  useDidShow(() => {
    load()
    loadParties(filter)
  })
  const pickFilter = (f: LobbyFilter) => {
    setFilter(f)
    loadParties(f)
  }
  const days = Array.from({ length: 8 }, (_, i) => dayOf(Date.now(), i))

  const openParty = (p: Party) => nav.to(`${ROUTES.customer.PartyDetail}?id=${p.id}`)

  const cancel = async (r: Reservation) => {
    let text = t('确定取消这条预约？')
    if (r.deposit_status === 'PAID' && settings) {
      const late = Date.parse(r.start_at) - Date.now() < settings.deposit_refund_hours * 3600 * 1000
      text = late ? t('距开始不足 {{hours}} 小时，押金不退。确定取消？', { hours: settings.deposit_refund_hours }) : t('押金将原路退回。确定取消？')
    }
    if (!(await confirm(t('取消预约'), text))) return
    setBusy(true)
    try {
      await rsv.cancel(r.id)
      toast(t('已取消'))
      await load()
    } catch (e) {
      toast(errorText(e))
    } finally {
      setBusy(false)
    }
  }

  const depositText = (r: Reservation) => {
    if (!r.deposit_fen) return ''
    if (r.deposit_forfeited) return ` · ${t('押金 {{amount}} 未退', { amount: yuan(r.deposit_fen) })}`
    if (r.deposit_refunded_fen) return ` · ${t('押金已退 {{amount}}', { amount: yuan(r.deposit_refunded_fen) })}`
    if (r.deposit_status === 'PAID') return ` · ${t('押金 {{amount}} 已付', { amount: yuan(r.deposit_fen) })}`
    return ` · ${t('押金 {{amount}}', { amount: yuan(r.deposit_fen) })}`
  }

  return (
    <View className='page c10'>
      {/* 定稿 C-10：页标题 + 通栏深色分段 */}
      <Text className='page__title c10__title'>{t('组局')}</Text>
      <View className='seg seg--dark c10__seg'>
        <Text className={`seg__item ${tab === 'reserve' ? 'seg__item--active' : ''}`} onClick={() => setTab('reserve')}>
          {t('预约')}
        </Text>
        <Text className={`seg__item ${tab === 'party' ? 'seg__item--active' : ''}`} onClick={() => setTab('party')}>
          {t('拼团')}
        </Text>
      </View>
      {tab === 'party' && session && settings && (
        <>
          <View className='chips chips--scroll'>
            <Text className={`chip ${!filter.day ? 'chip--on' : ''}`} onClick={() => pickFilter({ ...filter, day: undefined })}>
              {t('全部日期')}
            </Text>
            {days.map((d, i) => (
              <Text key={d} className={`chip ${filter.day === d ? 'chip--on' : ''}`} onClick={() => pickFilter({ ...filter, day: d })}>
                {i === 0 ? t('今天') : i === 1 ? t('明天') : fmtMonthDay(d)}
              </Text>
            ))}
          </View>
          <View className='chips'>
            <Text
              className={`chip ${filter.beginner_friendly ? 'chip--on' : ''}`}
              onClick={() => pickFilter({ ...filter, beginner_friendly: !filter.beginner_friendly })}
            >
              {t('新手友好')}
            </Text>
            <Text className={`chip ${filter.has_spots ? 'chip--on' : ''}`} onClick={() => pickFilter({ ...filter, has_spots: !filter.has_spots })}>
              {t('只看有空位')}
            </Text>
          </View>
          {myParties.length > 0 && (
            <>
              <Text className='card__title'>{t('我的拼团')}</Text>
              {myParties.map((p) => (
                <PartyCard key={p.id} party={p} onClick={() => openParty(p)} />
              ))}
            </>
          )}
          <Text className='card__title'>{t('组局大厅')}</Text>
          {lobby.length === 0 && (
            <View className='card center muted'>
              <Text>{t('暂时没有拼团，发起一个吧')}</Text>
            </View>
          )}
          {lobby.map((p) => (
            <PartyCard key={p.id} party={p} onClick={() => openParty(p)} />
          ))}
          <View className='c10__fab' onClick={() => nav.to(ROUTES.customer.PartyNew)}>
            <Text>{t('发起拼团')}</Text>
          </View>
        </>
      )}
      {tab === 'reserve' && session && settings && (
        <>
          <View className='card c10__new' onClick={() => nav.to(ROUTES.customer.ReserveNew)}>
            <View>
              <Text className='c10__new-title'>{t('新建预约')}</Text>
              <View className='muted'>{t('选好时间和人数，店员到时为你安排桌位')}</View>
            </View>
            <Text className='btn btn--primary btn--small'>{t('预约')}</Text>
          </View>
          <Text className='card__title'>{t('我的预约')}</Text>
          {mine.length === 0 && (
            <View className='card center muted'>
              <Text>{t('还没有预约')}</Text>
            </View>
          )}
          {mine.map((r) => (
            <View key={r.id} className='card c10__rsv'>
              <View className='row'>
                <Text className='c10__rsv-time'>{slotText(r.start_at, r.end_at)}</Text>
                <Text className={`tag ${RSV_TONE[r.status] ?? ''}`}>{t(RSV_STATUS[r.status])}</Text>
              </View>
              <Text className='muted'>
                {t('{{count}} 人', { count: r.party_size })} · {minutesText(r.minutes)}
                {depositText(r)}
              </Text>
              {r.held_table_code && <View className='c10__held'>{t('已为你预留 {{code}}', { code: r.held_table_code })}</View>}
              {r.wish_titles.length > 0 && <View className='muted'>{t('想玩：{{names}}', { names: r.wish_titles.map((w) => w.name).join(t('、')) })}</View>}
              {r.cancel_reason && r.status === 'CANCELLED' && <View className='muted'>{t('原因：{{reason}}', { reason: tt(r.cancel_reason) })}</View>}
              {ACTIVE(r) && (
                <View className='c10__actions'>
                  {r.deposit_pay_code && (
                    <Text className='btn btn--primary btn--small' onClick={() => nav.to(`${ROUTES.customer.C07Pay}?code=${r.deposit_pay_code}`)}>
                      {t('付押金')}
                    </Text>
                  )}
                  <Text className='btn btn--ghost btn--small' onClick={() => nav.to(`${ROUTES.customer.ReserveNew}?id=${r.id}`)}>
                    {t('修改')}
                  </Text>
                  <Text className={`btn btn--ghost btn--small ${busy ? 'btn--disabled' : ''}`} onClick={() => !busy && cancel(r)}>
                    {t('取消预约')}
                  </Text>
                </View>
              )}
            </View>
          ))}
          <Text className='muted'>{t('到店后告诉店员你的预约，店员会为你安排桌位。')}</Text>
        </>
      )}
      <TabBar tabs={CUSTOMER_TABS} current={ROUTES.customer.C10Party} />
    </View>
  )
}
