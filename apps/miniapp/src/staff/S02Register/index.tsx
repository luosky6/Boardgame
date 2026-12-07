import { Button, Text, View } from '@tarojs/components'
import { useDidShow, useRouter } from '@tarojs/taro'
import { useState } from 'react'
import { confirm, nav, scan, toast, track } from '@/adapters'
import { useSession } from '@/hooks/useSession'
import { ROUTES } from '@/routes'
import { ApiError, errorText } from '@/services/api'
import { slotText } from '@/services/reserveTime'
import { rsv, type Party, type Reservation } from '@/services/rsv'
import { ses } from '@/services/ses'
import { usePageView } from '@/hooks/usePageView'
import MessageBell from '@/components/MessageBell'

const MAX = 30

/**
 * S-02 入桌登记（S4 spec §4.2）：选人数，可选扫会员码（只记录，提交时一起绑定），确认后计时开始。
 * 空桌登记即锁桌；人数超过建议容量只提示不拒绝。
 * S7a：可关联今天待到店的预约（人数自动带入）；登记到被别的预约预留的桌要二次确认。
 * S7b：也可关联今天已成团的拼团（人数带入成员数）；预约和拼团只能选一个。
 */
export default function S02Register() {
  usePageView('S-02')
  const { params } = useRouter()
  const tableId = params.table_id ?? ''
  const code = params.code ?? ''
  const capacity = Number(params.capacity ?? 0)
  const { can } = useSession({ staff: true })
  const [count, setCount] = useState(Math.max(1, Math.min(capacity || 1, 4)))
  const [codes, setCodes] = useState<string[]>([])
  const [busy, setBusy] = useState(false)
  const [arrivals, setArrivals] = useState<Reservation[]>([])
  const [parties, setParties] = useState<Party[]>([])
  const [linked, setLinked] = useState<Reservation>()
  const [linkedParty, setLinkedParty] = useState<Party>()

  // 没有 ses.seat.add 时接口 403，按没有预约处理
  useDidShow(() => {
    rsv
      .arrivals()
      .then((a) => (setArrivals(a.reservations), setParties(a.parties)))
      .catch(() => (setArrivals([]), setParties([])))
  })

  const link = (r: Reservation) => {
    setLinkedParty(undefined)
    if (linked?.id === r.id) return setLinked(undefined)
    setLinked(r)
    setCount(Math.min(MAX, r.party_size))
  }

  const linkParty = (p: Party) => {
    setLinked(undefined)
    if (linkedParty?.id === p.id) return setLinkedParty(undefined)
    setLinkedParty(p)
    setCount(Math.min(MAX, p.member_count))
  }

  const scanCode = async () => {
    if (codes.length >= count) return toast('会员码数量不能超过人数')
    const res = await scan.scan()
    if (!res) return
    if (codes.includes(res.value)) return toast('这张会员码已扫过')
    setCodes([...codes, res.value])
  }

  const submit = async (confirmHeld = false) => {
    setBusy(true)
    try {
      track.track('staff_action', { action: 'register', players: count, bound: codes.length })
      const out = await ses.register(tableId, count, codes, { reservationId: linked?.id, partyId: linkedParty?.id, confirmHeld })
      toast(out.over_capacity ? `已登记，超过建议人数 ${out.capacity}` : `已登记 ${count} 位`)
      nav.redirect(`${ROUTES.staff.S03Session}?id=${out.id}`)
    } catch (e) {
      if (e instanceof ApiError && e.code === 'SES_TABLE_HELD') {
        setBusy(false)
        if (await confirm('此桌已预定', e.message)) return submit(true)
        return
      }
      toast(errorText(e))
    } finally {
      setBusy(false)
    }
  }

  return (
    <View className='page page--with-bar'>
      <MessageBell />
      <View className='head'>
        <Text className='page__title'>入桌登记 · {code}</Text>
        <Text className='tag tag--success'>空闲</Text>
      </View>
      <Text className='head__sub'>{capacity > 0 ? `${capacity} 人桌 · ` : ''}登记即锁桌</Text>
      <View className='list'>
        <View className='list__row'>
          <View className='list__main'>
            <Text className='list__title'>人数</Text>
            <Text className={capacity > 0 && count > capacity ? 'error' : 'muted'}>
              {capacity > 0 && count > capacity ? `超过建议人数 ${capacity}，仍可登记` : capacity > 0 ? `超过 ${capacity} 人只提示，不拒绝` : '超过建议人数只提示，不拒绝'}
            </Text>
          </View>
          <View className='stepper'>
            <Text className='stepper__btn' onClick={() => setCount(Math.max(1, count - 1))}>
              −
            </Text>
            <Text className='stepper__value'>{count}</Text>
            <Text className='stepper__btn stepper__btn--plus' onClick={() => setCount(Math.min(MAX, count + 1))}>
              +
            </Text>
          </View>
        </View>
      </View>
      {arrivals.length > 0 && (
        <>
          <View className='group'>
            <Text>关联今天的预约（可选）</Text>
          </View>
          <View className='list'>
            {arrivals.map((r) => {
              const on = linked?.id === r.id
              return (
                <View key={r.id} className='list__row' onClick={() => link(r)}>
                  <Text className={`check ${on ? 'check--on' : ''}`}>{on ? '✓' : ''}</Text>
                  <View className='list__main'>
                    <Text className='list__title'>
                      {slotText(r.start_at, r.end_at)} · {r.party_size} 人
                    </Text>
                    <Text className='muted'>
                      {r.user_id ? r.user_nickname || r.user_code : r.note || '电话预定'}
                      {r.held_table_code ? ` · 预留 ${r.held_table_code}` : ''}
                      {r.wish_titles.length > 0 ? ` · 想玩 ${r.wish_titles.map((t) => t.name).join('、')}` : ''}
                    </Text>
                  </View>
                  {on && <Text className='tag tag--brand'>人数已带入</Text>}
                </View>
              )
            })}
          </View>
        </>
      )}
      {parties.length > 0 && (
        <>
          <View className='group'>
            <Text>关联今天已成团的拼团（可选）</Text>
            {arrivals.length > 0 && <Text className='muted'>和预约只能选一个</Text>}
          </View>
          <View className='list'>
            {parties.map((p) => {
              const on = linkedParty?.id === p.id
              return (
                <View key={p.id} className='list__row' onClick={() => linkParty(p)}>
                  <Text className={`check ${on ? 'check--on' : ''}`}>{on ? '✓' : ''}</Text>
                  <View className='list__main'>
                    <Text className='list__title'>
                      {slotText(p.start_at, p.end_at)} {p.title?.name ?? '拼团'}
                    </Text>
                    <Text className='muted'>{p.member_count} 人成团</Text>
                  </View>
                  {on && <Text className='tag tag--brand'>人数已带入</Text>}
                </View>
              )
            })}
          </View>
        </>
      )}
      <View className='list'>
        <View className='list__row'>
          <View className='list__main'>
            <Text className='list__title'>会员码（可选） · 已扫 {codes.length} 张</Text>
            {codes.length > 0 && (
              <Text className='muted' onClick={() => setCodes([])}>
                清空
              </Text>
            )}
          </View>
          {can('ses.seat.bind') && (
            <Text className='btn btn--soft btn--small' onClick={scanCode}>
              扫会员码
            </Text>
          )}
        </View>
      </View>
      <View className='note'>
        计时从确认登记时开始。没有会员码的玩家以访客编号（{code}-01…）计时，之后可以扫码或由顾客自己绑定。
      </View>
      <View className='bottom-bar'>
        <View className='list__main'>
          <Text className='muted'>
            {count} 人 · 会员 {Math.min(codes.length, count)}、访客 {Math.max(0, count - codes.length)}
          </Text>
          <Text className='muted' onClick={() => nav.backOr(ROUTES.staff.S01Tables)}>
            返回
          </Text>
        </View>
        <Button type='primary' loading={busy || undefined} disabled={(busy || !tableId) || undefined} onClick={() => submit()}>
          确认登记 {count} 位，开始计时
        </Button>
      </View>
    </View>
  )
}
