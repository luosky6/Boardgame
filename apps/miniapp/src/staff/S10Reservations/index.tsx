import { Button, Input, Text, View } from '@tarojs/components'
import { useDidShow, useRouter } from '@tarojs/taro'
import { useCallback, useState } from 'react'
import { toast } from '@/adapters'
import PartyCard from '@/components/PartyCard'
import ReservationForm, { type FormValues, type TableChoice } from '@/components/ReservationForm'
import { useSession } from '@/hooks/useSession'
import { errorText } from '@/services/api'
import { yuan } from '@/services/money'
import { dayOf, isoToLocal, minutesText } from '@/services/reserveTime'
import { ACTIVE, PARTY_ACTIVE, RSV_STATUS, party as partyApi, rsv, timeChange, type Party, type Reservation, type RsvSettings } from '@/services/rsv'
import { ses } from '@/services/ses'
import Icon from '@/components/Icon'
import { usePageView } from '@/hooks/usePageView'
import './index.scss'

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

  const days = Array.from({ length: DAYS }, (_, i) => dayOf(Date.now(), i))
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

  // 定稿 S-10：列表只露姓氏 + *，完整昵称和编号在修改表单里
  const who = (r: Reservation) => (r.user_id ? `${(r.user_nickname || '顾客').slice(0, 1)}*` : '未关联顾客')
  const pill = (r: Reservation) =>
    r.status === 'CONFIRMED' && r.deposit_status === 'PAID' ? '已付押金' : RSV_STATUS[r.status]

  return (
    <View className='page s10'>
      {creating && settings && (
        <ReservationForm settings={settings} staff tables={tables} busy={busy} submitText='确认代建' onSubmit={create} onCancel={() => setCreating(false)} />
      )}
      <View className='seg seg--dark'>
        <Text className={`seg__item ${tab === 'reserve' ? 'seg__item--active' : ''}`} onClick={() => setTab('reserve')}>
          预约 {items.filter(ACTIVE).length}
        </Text>
        <Text className={`seg__item ${tab === 'party' ? 'seg__item--active' : ''}`} onClick={() => setTab('party')}>
          拼团 {parties.filter(PARTY_ACTIVE).length}
        </Text>
      </View>
      <View className='days'>
        {days.map((d) => {
          const rel = d === dayOf(Date.now()) ? '今天' : d === dayOf(Date.now(), 1) ? '明天' : ''
          const wd = '日一二三四五六'[new Date(`${d}T12:00:00+08:00`).getDay()]
          return (
            <View key={d} className={`days__item ${d === day ? 'days__item--on' : ''}`} onClick={() => pickDay(d)}>
              <Text className='days__k'>{rel || `周${wd}`}</Text>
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
            <View key={r.id} className='card s10-rsv'>
              <View className='row'>
                <Text className='s10-rsv__title'>
                  <Text className='s10-rsv__time'>{isoToLocal(r.start_at).time}</Text>
                  {who(r)} · {r.party_size} 人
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
                  {pill(r)}
                </Text>
              </View>
              <View className='muted'>
                {r.wish_titles.length > 0 ? `想玩 ${r.wish_titles.map((t) => t.name).join('、')}` : `${minutesText(r.minutes)}`}
                {r.by_staff ? ' · 店员代建' : ''}
                {r.deposit_fen ? ` · 押金 ${yuan(r.deposit_fen)}` : ''}
              </View>
              {r.note && <View className='muted'>备注：{r.note}</View>}
              {r.cancel_reason && <View className='muted'>取消原因：{r.cancel_reason}</View>}
              <View className='row s10-rsv__foot'>
                <Text className='muted'>{r.held_table_code ? `预留 ${r.held_table_code}` : '未指定桌位'}</Text>
                {ACTIVE(r) && cancelling !== r.id && (
                  <View className='row s10-rsv__ops'>
                    <Text className='btn btn--ghost btn--small' onClick={() => (setCreating(false), setEditing(r.id))}>
                      修改
                    </Text>
                    <Text className='btn btn--ghost btn--small' onClick={() => (setCancelling(r.id), setReason(''))}>
                      取消
                    </Text>
                  </View>
                )}
              </View>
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
      {!creating && settings && (
        <View className='fab s10__fab' onClick={() => (setEditing(undefined), setCreating(true))}>
          <Icon name='plus' size={32} />
          <Text>代客预约</Text>
        </View>
      )}
    </View>
  )
}
