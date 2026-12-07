import { Button, Input, Text, View } from '@tarojs/components'
import { useDidShow, useRouter } from '@tarojs/taro'
import { useCallback, useState } from 'react'
import { nav, toast } from '@/adapters'
import PartyCard from '@/components/PartyCard'
import ReservationForm, { type FormValues, type TableChoice } from '@/components/ReservationForm'
import { useSession } from '@/hooks/useSession'
import { ROUTES } from '@/routes'
import { errorText } from '@/services/api'
import { yuan } from '@/services/money'
import { dayOf, minutesText, slotText } from '@/services/reserveTime'
import { ACTIVE, PARTY_ACTIVE, RSV_STATUS, party as partyApi, rsv, timeChange, type Party, type Reservation, type RsvSettings } from '@/services/rsv'
import { ses } from '@/services/ses'
import { usePageView } from '@/hooks/usePageView'
import MessageBell from '@/components/MessageBell'

const DAYS = 15

/**
 * S-10 预约管理（S7a）：按营业日看预约；代客人建预约（电话预定，可指定桌位、扫会员码关联）；修改；取消（填原因）。
 * 拼团分页（S7b）：某营业日的拼团（含已取消、已结束），可取消（填原因）。`?day=YYYY-MM-DD` 直接打开某个营业日。
 */
export default function S10Reservations() {
  usePageView('S-10')
  useSession({ staff: true })
  const { params } = useRouter()
  const [day, setDay] = useState(params.day && /^\d{4}-\d{2}-\d{2}$/.test(params.day) ? params.day : dayOf(Date.now()))
  const [tab, setTab] = useState<'reserve' | 'party'>('reserve')
  const [items, setItems] = useState<Reservation[]>([])
  const [parties, setParties] = useState<Party[]>([])
  const [settings, setSettings] = useState<RsvSettings>()
  const [tables, setTables] = useState<TableChoice[]>([])
  const [creating, setCreating] = useState(false)
  const [editing, setEditing] = useState<string>()
  const [cancelling, setCancelling] = useState<string>()
  const [reason, setReason] = useState('')
  const [busy, setBusy] = useState(false)

  const load = useCallback(async (d: string) => {
    try {
      const [r, p] = await Promise.all([rsv.byDay(d), partyApi.byDay(d)])
      setItems(r)
      setParties(p)
    } catch (e) {
      toast(errorText(e))
    }
  }, [])
  useDidShow(() => {
    load(day)
    rsv
      .settings()
      .then(setSettings)
      .catch(() => undefined)
    ses
      .board()
      .then((b) => setTables(b.tables.filter((t) => t.service_status === 'IN_SERVICE').map((t) => ({ id: t.table_id, code: t.code }))))
      .catch(() => setTables([]))
  })

  const days = Array.from({ length: DAYS }, (_, i) => dayOf(Date.now(), i - 1))
  const pickDay = (d: string) => {
    setDay(d)
    load(d)
  }

  const run = async (fn: () => Promise<unknown>, done: string) => {
    setBusy(true)
    try {
      await fn()
      toast(done)
      setCreating(false)
      setEditing(undefined)
      setCancelling(undefined)
      setReason('')
      await load(day)
    } catch (e) {
      toast(errorText(e))
    } finally {
      setBusy(false)
    }
  }

  const create = (v: FormValues) =>
    run(
      () =>
        rsv.staffCreate({
          start_at: v.start_at,
          minutes: v.minutes,
          party_size: v.party_size,
          wish_title_ids: v.wish_title_ids,
          held_table_id: v.held_table_id ?? null,
          note: v.note || null,
          identity_code: v.identity_code ?? null
        }),
      '已代建预约'
    )

  const update = (r: Reservation, v: FormValues) =>
    run(
      () =>
        rsv.update(r.id, {
          version: r.version,
          ...timeChange(r, v),
          party_size: v.party_size,
          wish_title_ids: v.wish_title_ids,
          held_table_id: v.held_table_id ?? null,
          clear_table: !v.held_table_id,
          note: v.note ?? ''
        }),
      '已修改'
    )

  const who = (r: Reservation) => (r.user_id ? `${r.user_nickname || '顾客'}（${r.user_code}）` : '未关联顾客')

  return (
    <View className='page'>
      <MessageBell />
      <Text className='page__title'>预约与拼团</Text>
      {creating && settings && (
        <ReservationForm settings={settings} staff tables={tables} busy={busy} submitText='确认代建' onSubmit={create} onCancel={() => setCreating(false)} />
      )}
      <View className='seg seg--dark'>
        <Text className={`seg__item ${tab === 'reserve' ? 'seg__item--active' : ''}`} onClick={() => setTab('reserve')}>
          预约（{items.length}）
        </Text>
        <Text className={`seg__item ${tab === 'party' ? 'seg__item--active' : ''}`} onClick={() => setTab('party')}>
          拼团（{parties.length}）
        </Text>
      </View>
      <View className='days'>
        {days.map((d) => {
          const today = d === dayOf(Date.now())
          const wd = '日一二三四五六'[new Date(`${d}T12:00:00+08:00`).getDay()]
          return (
            <View key={d} className={`days__item ${d === day ? 'days__item--on' : ''}`} onClick={() => pickDay(d)}>
              <Text className='days__k'>{today ? '今天' : `周${wd}`}</Text>
              <Text className='days__v'>{d.slice(5).replace('-', '/')}</Text>
            </View>
          )
        })}
      </View>
      {tab === 'party' && parties.length === 0 && (
        <View className='card center muted'>
          <Text>这天没有拼团</Text>
        </View>
      )}
      {tab === 'party' &&
        parties.map((p) => (
          <PartyCard key={p.id} party={p}>
            {p.members && p.members.length > 0 && <Text className='muted'>成员：{p.members.map((m) => m.nickname).join('、')}</Text>}
            {p.intro && <Text className='muted'>介绍：{p.intro}</Text>}
            {PARTY_ACTIVE(p) && cancelling !== p.id && (
              <Button size='mini' onClick={() => (setCancelling(p.id), setReason(''))}>
                取消拼团
              </Button>
            )}
            {cancelling === p.id && (
              <View>
                <Input className='field' placeholder='取消原因（必填，会通知成员）' maxlength={200} value={reason} onInput={(e) => setReason(e.detail.value)} />
                <View className='row'>
                  <Button
                    size='mini'
                    type='warn'
                    disabled={busy || !reason.trim() || undefined}
                    onClick={() => run(() => partyApi.cancel(p.id, reason.trim()), '已取消')}
                  >
                    确认取消
                  </Button>
                  <Button size='mini' onClick={() => setCancelling(undefined)}>
                    返回
                  </Button>
                </View>
              </View>
            )}
          </PartyCard>
        ))}
      {tab === 'reserve' && items.length === 0 && (
        <View className='card center muted'>
          <Text>这天没有预约</Text>
        </View>
      )}
      {tab === 'reserve' &&
        items.map((r) =>
          editing === r.id && settings ? (
            <ReservationForm
              key={r.id}
              settings={settings}
              staff
              tables={tables}
              initial={r}
              busy={busy}
              submitText='保存修改'
              onSubmit={(v) => update(r, v)}
              onCancel={() => setEditing(undefined)}
            />
          ) : (
            <View key={r.id} className='card'>
              <View className='row'>
                <Text className='list__title'>
                  {slotText(r.start_at, r.end_at)} · {r.party_size} 人
                </Text>
                <Text
                  className={`tag ${
                    r.status === 'NO_SHOW' || r.status === 'CANCELLED'
                      ? 'tag--danger'
                      : r.status === 'PENDING'
                        ? 'tag--warning'
                        : 'tag--success'
                  }`}
                >
                  {RSV_STATUS[r.status]}
                </Text>
              </View>
              <Text className='muted'>
                {who(r)} · {minutesText(r.minutes)}
                {r.held_table_code ? ` · 预留 ${r.held_table_code}` : ''}
                {r.by_staff ? ' · 店员代建' : ''}
                {r.deposit_fen ? ` · 押金 ${yuan(r.deposit_fen)}` : ''}
              </Text>
              {r.note && <Text className='muted'>备注：{r.note}</Text>}
              {r.wish_titles.length > 0 && <Text className='muted'>想玩：{r.wish_titles.map((t) => t.name).join('、')}</Text>}
              {r.cancel_reason && <Text className='muted'>取消原因：{r.cancel_reason}</Text>}
              {ACTIVE(r) && cancelling !== r.id && (
                <View className='row row--end'>
                  <Button size='mini' onClick={() => (setCreating(false), setEditing(r.id))}>
                    修改
                  </Button>
                  <Button size='mini' onClick={() => (setCancelling(r.id), setReason(''))}>
                    取消预约
                  </Button>
                </View>
              )}
              {cancelling === r.id && (
                <View>
                  <Input className='field' placeholder='取消原因（必填）' maxlength={200} value={reason} onInput={(e) => setReason(e.detail.value)} />
                  <View className='row'>
                    <Button
                      size='mini'
                      type='warn'
                      disabled={busy || !reason.trim() || undefined}
                      onClick={() => run(() => rsv.cancel(r.id, reason.trim()), '已取消')}
                    >
                      确认取消
                      {r.deposit_status === 'PAID' ? '（押金全额退还）' : ''}
                    </Button>
                    <Button size='mini' onClick={() => setCancelling(undefined)}>
                      返回
                    </Button>
                  </View>
                </View>
              )}
            </View>
          )
        )}
      <Text className='btn btn--ghost' onClick={() => nav.backOr(ROUTES.staff.S09More)}>
        返回
      </Text>
      {!creating && settings && (
        <View className='fab' onClick={() => (setEditing(undefined), setCreating(true))}>
          <Text>＋ 代客预约</Text>
        </View>
      )}
    </View>
  )
}
