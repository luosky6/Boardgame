import { Button, Text, View } from '@tarojs/components'
import { useDidShow } from '@tarojs/taro'
import { useCallback, useState } from 'react'
import { confirm, nav, toast, track } from '@/adapters'
import '@/components/GameBlocks/index.scss'
import PartyCard from '@/components/PartyCard'
import PartyForm from '@/components/PartyForm'
import ReservationForm, { type FormValues } from '@/components/ReservationForm'
import TabBar from '@/components/TabBar'
import { useSession } from '@/hooks/useSession'
import { CUSTOMER_TABS, ROUTES } from '@/routes'
import { errorText } from '@/services/api'
import { yuan } from '@/services/money'
import { dayOf, minutesText, slotText } from '@/services/reserveTime'
import {
  ACTIVE,
  RSV_STATUS,
  party as partyApi,
  rsv,
  timeChange,
  type LobbyFilter,
  type Party,
  type PartyIn,
  type Reservation,
  type RsvSettings
} from '@/services/rsv'
import { usePageView } from '@/hooks/usePageView'

type Tab = 'reserve' | 'party'

/**
 * C-10 组局：预约分页（S7a）——新建预约、我的预约（修改、取消、去付押金）；
 * 拼团分页（S7b）——组局大厅（按日期、新手友好、有空位筛选）、我的拼团、发起拼团。点卡片进详情。
 */
export default function C10Party() {
  usePageView('C-10')
  const { session } = useSession()
  const [tab, setTab] = useState<Tab>('reserve')
  const [settings, setSettings] = useState<RsvSettings>()
  const [mine, setMine] = useState<Reservation[]>([])
  const [creating, setCreating] = useState(false)
  const [editing, setEditing] = useState<Reservation>()
  const [busy, setBusy] = useState(false)
  const [lobby, setLobby] = useState<Party[]>([])
  const [myParties, setMyParties] = useState<Party[]>([])
  const [filter, setFilter] = useState<LobbyFilter>({})
  const [creatingParty, setCreatingParty] = useState(false)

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

  const createParty = async (v: PartyIn) => {
    setBusy(true)
    try {
      const p = await partyApi.create(v)
      toast('已发起')
      setCreatingParty(false)
      nav.to(`${ROUTES.customer.PartyDetail}?id=${p.id}`)
    } catch (e) {
      toast(errorText(e))
    } finally {
      setBusy(false)
    }
  }
  const openParty = (p: Party) => nav.to(`${ROUTES.customer.PartyDetail}?id=${p.id}`)

  const run = async (fn: () => Promise<Reservation>, done: string) => {
    setBusy(true)
    try {
      const r = await fn()
      toast(done)
      setCreating(false)
      setEditing(undefined)
      await load()
      if (r.deposit_pay_code) nav.to(`${ROUTES.customer.C07Pay}?code=${r.deposit_pay_code}`)
    } catch (e) {
      toast(errorText(e))
    } finally {
      setBusy(false)
    }
  }

  const create = (v: FormValues) =>
    run(() => rsv.create({ start_at: v.start_at, minutes: v.minutes, party_size: v.party_size, wish_title_ids: v.wish_title_ids }), '已预约')

  const update = (r: Reservation, v: FormValues) =>
    run(
      () =>
        rsv.update(r.id, {
          version: r.version,
          ...timeChange(r, v),
          party_size: v.party_size,
          wish_title_ids: v.wish_title_ids,
          clear_table: false
        }),
      '已修改'
    )

  const cancel = async (r: Reservation) => {
    let text = '确定取消这条预约？'
    if (r.deposit_status === 'PAID' && settings) {
      const late = Date.parse(r.start_at) - Date.now() < settings.deposit_refund_hours * 3600 * 1000
      text = late ? `距开始不足 ${settings.deposit_refund_hours} 小时，押金不退。确定取消？` : '押金将原路退回。确定取消？'
    }
    if (!(await confirm('取消预约', text))) return
    setBusy(true)
    try {
      await rsv.cancel(r.id)
      toast('已取消')
      await load()
    } catch (e) {
      toast(errorText(e))
    } finally {
      setBusy(false)
    }
  }

  const depositText = (r: Reservation) => {
    if (!r.deposit_fen) return ''
    if (r.deposit_forfeited) return ` · 押金 ${yuan(r.deposit_fen)} 未退`
    if (r.deposit_refunded_fen) return ` · 押金已退 ${yuan(r.deposit_refunded_fen)}`
    if (r.deposit_status === 'PAID') return ` · 押金 ${yuan(r.deposit_fen)} 已付`
    return ` · 押金 ${yuan(r.deposit_fen)}`
  }

  return (
    <View className='page'>
      <Text className='page__title'>组局</Text>
      <View className='chips'>
        <Text className={`chip ${tab === 'reserve' ? 'chip--on' : ''}`} onClick={() => setTab('reserve')}>
          预约
        </Text>
        <Text className={`chip ${tab === 'party' ? 'chip--on' : ''}`} onClick={() => setTab('party')}>
          拼团
        </Text>
      </View>
      {tab === 'party' && session && settings && (
        <>
          {creatingParty ? (
            <PartyForm settings={settings} busy={busy} onSubmit={createParty} onCancel={() => setCreatingParty(false)} />
          ) : (
            <Button type='primary' onClick={() => setCreatingParty(true)}>
              发起拼团
            </Button>
          )}
          {myParties.length > 0 && (
            <>
              <Text className='card__title'>我的拼团</Text>
              {myParties.map((p) => (
                <PartyCard key={p.id} party={p} onClick={() => openParty(p)} />
              ))}
            </>
          )}
          <Text className='card__title'>组局大厅</Text>
          <View className='chips'>
            <Text className={`chip ${!filter.day ? 'chip--on' : ''}`} onClick={() => pickFilter({ ...filter, day: undefined })}>
              全部日期
            </Text>
            {days.map((d, i) => (
              <Text key={d} className={`chip ${filter.day === d ? 'chip--on' : ''}`} onClick={() => pickFilter({ ...filter, day: d })}>
                {i === 0 ? '今天' : i === 1 ? '明天' : d.slice(5)}
              </Text>
            ))}
          </View>
          <View className='chips'>
            <Text
              className={`chip ${filter.beginner_friendly ? 'chip--on' : ''}`}
              onClick={() => pickFilter({ ...filter, beginner_friendly: !filter.beginner_friendly })}
            >
              新手友好
            </Text>
            <Text className={`chip ${filter.has_spots ? 'chip--on' : ''}`} onClick={() => pickFilter({ ...filter, has_spots: !filter.has_spots })}>
              只看有空位
            </Text>
          </View>
          {lobby.length === 0 && (
            <View className='card center muted'>
              <Text>暂时没有拼团，发起一个吧</Text>
            </View>
          )}
          {lobby.map((p) => (
            <PartyCard key={p.id} party={p} onClick={() => openParty(p)} />
          ))}
        </>
      )}
      {tab === 'reserve' && session && settings && (
        <>
          {creating ? (
            <ReservationForm settings={settings} busy={busy} submitText='提交预约' onSubmit={create} onCancel={() => setCreating(false)} />
          ) : (
            !editing && (
              <Button
                type='primary'
                onClick={() => {
                  track.track('reservation_start')
                  setCreating(true)
                }}
              >
                新建预约
              </Button>
            )
          )}
          <Text className='card__title'>我的预约</Text>
          {mine.length === 0 && (
            <View className='card center muted'>
              <Text>还没有预约</Text>
            </View>
          )}
          {mine.map((r) =>
            editing?.id === r.id ? (
              <ReservationForm key={r.id} settings={settings} initial={r} busy={busy} submitText='保存修改' onSubmit={(v) => update(r, v)} onCancel={() => setEditing(undefined)} />
            ) : (
              <View key={r.id} className='card'>
                <View className='row'>
                  <Text>{slotText(r.start_at, r.end_at)}</Text>
                  <Text className={r.status === 'PENDING' ? 'error' : 'muted'}>{RSV_STATUS[r.status]}</Text>
                </View>
                <Text className='muted'>
                  {r.party_size} 人 · {minutesText(r.minutes)}
                  {r.held_table_code ? ` · 已为你预留 ${r.held_table_code}` : ''}
                  {depositText(r)}
                </Text>
                {r.wish_titles.length > 0 && <Text className='muted'>想玩：{r.wish_titles.map((t) => t.name).join('、')}</Text>}
                {r.cancel_reason && r.status === 'CANCELLED' && <Text className='muted'>原因：{r.cancel_reason}</Text>}
                {ACTIVE(r) && (
                  <View className='row'>
                    {r.deposit_pay_code && (
                      <Button size='mini' type='primary' onClick={() => nav.to(`${ROUTES.customer.C07Pay}?code=${r.deposit_pay_code}`)}>
                        付押金
                      </Button>
                    )}
                    <Button size='mini' onClick={() => (setCreating(false), setEditing(r))}>
                      修改
                    </Button>
                    <Button size='mini' disabled={busy || undefined} onClick={() => cancel(r)}>
                      取消预约
                    </Button>
                  </View>
                )}
              </View>
            )
          )}
          <Text className='muted'>到店后告诉店员你的预约，店员会为你安排桌位。</Text>
        </>
      )}
      <TabBar tabs={CUSTOMER_TABS} current={ROUTES.customer.C10Party} />
    </View>
  )
}
