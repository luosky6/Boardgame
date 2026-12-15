import { Button, Input, Text, View } from '@tarojs/components'
import { useDidShow, useRouter } from '@tarojs/taro'
import { useCallback, useState } from 'react'
import { toast } from '@/adapters'
import PartyCard from '@/components/PartyCard'
import ReservationForm, { type FormValues, type TableChoice } from '@/components/ReservationForm'
import { fmtWeekday, tt, useT } from '@/i18n'
import { useSession } from '@/hooks/useSession'
import { errorText } from '@/services/api'
import { yuan } from '@/services/money'
import { dayOf, isoToLocal, minutesText } from '@/services/reserveTime'
import { ACTIVE, PARTY_ACTIVE, RSV_STATUS, party as partyApi, rsv, timeChange, type Party, type Reservation, type RsvSettings } from '@/services/rsv'
import { ses } from '@/services/ses'
import Icon from '@/components/Icon'
import { usePageView } from '@/hooks/usePageView'
import './index.scss'

/**
 * S-10 预约管理（S7a）：按营业日看预约；代客人建预约（电话预定，可指定桌位、扫会员码关联）；修改；取消（填原因）。
 * 拼团分页（S7b）：某营业日的拼团（含已取消、已结束），可取消（填原因）。`?day=YYYY-MM-DD` 直接打开某个营业日。
 */
export default function S10Reservations() {
  usePageView('S-10')
  const { t } = useT()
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
      .then((b) => setTables(b.tables.filter((tb) => tb.service_status === 'IN_SERVICE').map((tb) => ({ id: tb.table_id, code: tb.code }))))
      .catch(() => setTables([]))
  })

  // 日期条跟随预约设置"最多提前几天"（后端可配置）；设置加载出来之前只显示今天
  const days = Array.from({ length: (settings?.max_days_ahead ?? 0) + 1 }, (_, i) => dayOf(Date.now(), i))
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
      t('已代建预约')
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
      t('已修改')
    )

  // 定稿 S-10：列表只露姓氏 + *，完整昵称和编号在修改表单里
  const who = (r: Reservation) => (r.user_id ? `${(r.user_nickname || t('顾客')).slice(0, 1)}*` : t('未关联顾客'))
  const pill = (r: Reservation) =>
    r.status === 'CONFIRMED' && r.deposit_status === 'PAID' ? t('已付押金') : t(RSV_STATUS[r.status])

  return (
    <View className='page s10'>
      {creating && settings && (
        <ReservationForm settings={settings} staff tables={tables} busy={busy} submitText={t('确认代建')} onSubmit={create} onCancel={() => setCreating(false)} />
      )}
      <View className='seg seg--dark'>
        <Text className={`seg__item ${tab === 'reserve' ? 'seg__item--active' : ''}`} onClick={() => setTab('reserve')}>
          {t('预约')} {items.filter(ACTIVE).length}
        </Text>
        <Text className={`seg__item ${tab === 'party' ? 'seg__item--active' : ''}`} onClick={() => setTab('party')}>
          {t('拼团')} {parties.filter(PARTY_ACTIVE).length}
        </Text>
      </View>
      <View className='days'>
        {days.map((d) => {
          const rel = d === dayOf(Date.now()) ? t('今天') : d === dayOf(Date.now(), 1) ? t('明天') : ''
          return (
            <View key={d} className={`days__item ${d === day ? 'days__item--on' : ''}`} onClick={() => pickDay(d)}>
              <Text className='days__k'>{rel || fmtWeekday(d)}</Text>
              <Text className='days__v'>{d.slice(5).replace('-', '/')}</Text>
            </View>
          )
        })}
      </View>
      {tab === 'party' && parties.length === 0 && (
        <View className='card center muted'>
          <Text>{t('这天没有拼团')}</Text>
        </View>
      )}
      {tab === 'party' &&
        parties.map((p) => (
          <PartyCard key={p.id} party={p}>
            {p.members && p.members.length > 0 && <Text className='muted'>{t('成员：{{names}}', { names: p.members.map((m) => m.nickname).join(t('、')) })}</Text>}
            {p.intro && <Text className='muted'>{t('介绍：{{text}}', { text: p.intro })}</Text>}
            {PARTY_ACTIVE(p) && cancelling !== p.id && (
              <Button size='mini' onClick={() => (setCancelling(p.id), setReason(''))}>
                {t('取消拼团')}
              </Button>
            )}
            {cancelling === p.id && (
              <View>
                <Input className='field' placeholder={t('取消原因（必填，会通知成员）')} maxlength={200} value={reason} onInput={(e) => setReason(e.detail.value)} />
                <View className='row'>
                  <Button
                    size='mini'
                    type='warn'
                    disabled={busy || !reason.trim() || undefined}
                    onClick={() => run(() => partyApi.cancel(p.id, reason.trim()), t('已取消'))}
                  >
                    {t('确认取消')}
                  </Button>
                  <Button size='mini' onClick={() => setCancelling(undefined)}>
                    {t('返回')}
                  </Button>
                </View>
              </View>
            )}
          </PartyCard>
        ))}
      {tab === 'reserve' && items.length === 0 && (
        <View className='card center muted'>
          <Text>{t('这天没有预约')}</Text>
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
              submitText={t('保存修改')}
              onSubmit={(v) => update(r, v)}
              onCancel={() => setEditing(undefined)}
            />
          ) : (
            <View key={r.id} className='card s10-rsv'>
              <View className='row'>
                <Text className='s10-rsv__title'>
                  <Text className='s10-rsv__time'>{isoToLocal(r.start_at).time}</Text>
                  {who(r)} · {t('{{count}} 人', { count: r.party_size })}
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
                {r.wish_titles.length > 0 ? t('想玩 {{names}}', { names: r.wish_titles.map((w) => w.name).join(t('、')) }) : `${minutesText(r.minutes)}`}
                {r.by_staff ? ` · ${t('店员代建')}` : ''}
                {r.deposit_fen ? ` · ${t('押金 {{amount}}', { amount: yuan(r.deposit_fen) })}` : ''}
              </View>
              {r.note && <View className='muted'>{t('备注：{{text}}', { text: r.note })}</View>}
              {r.cancel_reason && <View className='muted'>{t('取消原因：{{text}}', { text: tt(r.cancel_reason) })}</View>}
              <View className='row s10-rsv__foot'>
                <Text className='muted'>{r.held_table_code ? t('预留 {{code}}', { code: r.held_table_code }) : t('未指定桌位')}</Text>
                {ACTIVE(r) && cancelling !== r.id && (
                  <View className='row s10-rsv__ops'>
                    <Text className='btn btn--ghost btn--small' onClick={() => (setCreating(false), setEditing(r.id))}>
                      {t('修改')}
                    </Text>
                    <Text className='btn btn--ghost btn--small' onClick={() => (setCancelling(r.id), setReason(''))}>
                      {t('取消')}
                    </Text>
                  </View>
                )}
              </View>
              {cancelling === r.id && (
                <View>
                  <Input className='field' placeholder={t('取消原因（必填）')} maxlength={200} value={reason} onInput={(e) => setReason(e.detail.value)} />
                  <View className='row'>
                    <Button
                      size='mini'
                      type='warn'
                      disabled={busy || !reason.trim() || undefined}
                      onClick={() => run(() => rsv.cancel(r.id, reason.trim()), t('已取消'))}
                    >
                      {t('确认取消')}
                      {r.deposit_status === 'PAID' ? t('（押金全额退还）') : ''}
                    </Button>
                    <Button size='mini' onClick={() => setCancelling(undefined)}>
                      {t('返回')}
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
          <Text>{t('代客预约')}</Text>
        </View>
      )}
    </View>
  )
}
