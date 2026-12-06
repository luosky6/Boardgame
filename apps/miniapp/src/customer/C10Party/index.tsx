import { Button, Text, View } from '@tarojs/components'
import { useDidShow } from '@tarojs/taro'
import { useCallback, useState } from 'react'
import { confirm, nav, toast } from '@/adapters'
import '@/components/GameBlocks/index.scss'
import ReservationForm, { type FormValues } from '@/components/ReservationForm'
import TabBar from '@/components/TabBar'
import { useSession } from '@/hooks/useSession'
import { CUSTOMER_TABS, ROUTES } from '@/routes'
import { errorText } from '@/services/api'
import { yuan } from '@/services/money'
import { minutesText, slotText } from '@/services/reserveTime'
import { ACTIVE, RSV_STATUS, rsv, timeChange, type Reservation, type RsvSettings } from '@/services/rsv'

type Tab = 'reserve' | 'party'

/**
 * C-10 组局（S7a）：预约分页——新建预约、我的预约（修改、取消、去付押金）。拼团分页在 S7b。
 */
export default function C10Party() {
  const { session } = useSession()
  const [tab, setTab] = useState<Tab>('reserve')
  const [settings, setSettings] = useState<RsvSettings>()
  const [mine, setMine] = useState<Reservation[]>([])
  const [creating, setCreating] = useState(false)
  const [editing, setEditing] = useState<Reservation>()
  const [busy, setBusy] = useState(false)

  const load = useCallback(async () => {
    try {
      const [s, m] = await Promise.all([rsv.settings(), rsv.mine()])
      setSettings(s)
      setMine(m)
    } catch (e) {
      toast(errorText(e))
    }
  }, [])
  useDidShow(() => {
    load()
  })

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
      {tab === 'party' && (
        <View className='card center muted'>
          <Text>拼团即将开放</Text>
        </View>
      )}
      {tab === 'reserve' && session && settings && (
        <>
          {creating ? (
            <ReservationForm settings={settings} busy={busy} submitText='提交预约' onSubmit={create} onCancel={() => setCreating(false)} />
          ) : (
            !editing && (
              <Button type='primary' onClick={() => setCreating(true)}>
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
