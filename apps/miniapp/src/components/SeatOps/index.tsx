import { Button, Input, Picker, Text, View } from '@tarojs/components'
import { useState } from 'react'
import { confirm, nav, scan, toast, track } from '@/adapters'
import { ROUTES } from '@/routes'
import { errorText } from '@/services/api'
import { ses } from '@/services/ses'
import { clockText, timeToIso } from '@/services/timer'
import { txn } from '@/services/txn'

export interface OpSeat {
  id: string
  label: string
  nickname?: string | null
  bound: boolean
  sessionId: string
  startedAt: string
  /** ACTIVE 计时中 / QUOTED 结账中 */
  status?: string
  checkoutId?: string | null
}

interface Props {
  seats: OpSeat[]
  can: (perm: string) => boolean
  /** 服务端时间 − 本机时间 */
  offset: number
  onDone: () => void
}

type Op = 'unbind' | 'swap' | 'note' | 'correct' | 'remove' | 'leave' | 'debt' | 'writeoff'

const TITLES: Record<Op, string> = {
  unbind: '解除绑定',
  swap: '调换绑定',
  note: '备注',
  correct: '修正开始时间',
  remove: '移除',
  leave: '按实际离开时间结账',
  debt: '代结账转欠款',
  writeoff: '登记坏账'
}

/** 需要选离开时间的操作（不选 = 此刻） */
const TIMED: Op[] = ['correct', 'leave', 'debt', 'writeoff']

/**
 * 选中玩家后的操作条（S-01 桌况、S-03 会话详情共用）：绑定、解除 / 调换绑定、备注、修正开始时间、移除。
 * 需原因的操作都在这里填原因；扫会员码后先确认再提交（硬性规则 7）。
 */
export default function SeatOps({ seats, can, offset, onDone }: Props) {
  const [op, setOp] = useState<Op>()
  const [text, setText] = useState('')
  const [time, setTime] = useState('')
  const [busy, setBusy] = useState(false)
  const one = seats.length === 1 ? seats[0] : undefined
  const sameSession = seats.length === 2 && seats[0].sessionId === seats[1].sessionId
  const names = seats.map((s) => s.nickname || s.label).join('、')
  const quoted = seats.filter((s) => s.status === 'QUOTED')
  const allBound = seats.every((s) => s.bound)
  const noneBound = seats.every((s) => !s.bound)

  const run = async (fn: () => Promise<unknown>, done: string) => {
    setBusy(true)
    try {
      await fn()
      toast(done)
      setOp(undefined)
      setText('')
      onDone()
    } catch (e) {
      toast(errorText(e))
    } finally {
      setBusy(false)
    }
  }

  const bind = async () => {
    if (!one) return
    const result = await scan.scan()
    if (!result) return
    if (!(await confirm('绑定会员', `确认把顾客绑定到 ${one.label}？`))) return
    await run(() => ses.bind(one.id, result.value), '已绑定')
  }

  const open = (next: Op) => {
    setOp(next)
    setText(next === 'note' ? '' : '')
    setTime(next === 'correct' ? clockText(seats[0].startedAt) : '')
  }

  /** 会员价按付款人算（PAYER，S5b）时可扫付款人的会员码；不扫按玩家本人算 */
  const payerText = async (): Promise<string | undefined> => {
    const mode = await txn.memberPricing().catch(() => null)
    if (mode?.identity !== 'PAYER') return undefined
    if (!(await confirm('会员价按付款人算', '要扫付款人的会员码吗？不扫则按每位玩家本人的会员卡计算。'))) return undefined
    return (await scan.scan())?.value
  }

  const checkout = async (overrides: { at: string; reason: string } | null = null) => {
    const payer = await payerText()
    setBusy(true)
    try {
      track.track('staff_action', { action: 'checkout' })
      const co = await ses.startCheckout(
        seats.map((s) => s.id),
        overrides ? seats.map((s) => ({ seat_id: s.id, ended_at: overrides.at, reason: overrides.reason })) : [],
        payer
      )
      setOp(undefined)
      setText('')
      onDone()
      nav.to(`${ROUTES.staff.S07Checkout}?id=${co.id}`)
    } catch (e) {
      toast(errorText(e))
    } finally {
      setBusy(false)
    }
  }

  const ids = () => seats.map((s) => s.id)
  const endIso = () => (time ? timeToIso(time, Date.now() + offset) : undefined)

  const submit = () => {
    const reason = text.trim()
    if (op !== 'note' && !reason) return toast('请填写原因')
    if (op === 'unbind' && one) return run(() => ses.unbind(one.id, reason), '已解除绑定')
    if (op === 'swap') return run(() => ses.swap(seats[0].id, seats[1].id, reason), '已调换')
    if (op === 'note' && one) return run(() => ses.note(one.id, reason), '已保存备注')
    if (op === 'remove')
      return run(() => ses.remove(seats.map((s) => s.id), reason), '已移除')
    if (op === 'leave') {
      if (!time) return toast('请选择离开时间')
      return checkout({ at: endIso() as string, reason })
    }
    if (op === 'debt') return run(() => ses.debt(ids(), reason, endIso()), '已转欠款')
    if (op === 'writeoff') return run(() => ses.writeOff(ids(), reason, endIso()), '已登记坏账')
    if (op === 'correct') {
      if (!time) return toast('请选择开始时间')
      const iso = timeToIso(time, Date.now() + offset)
      return run(() => ses.correctStart(seats.map((s) => s.id), iso, reason), '已修正')
    }
  }

  if (!seats.length) return null
  if (quoted.length) {
    const checkoutId = quoted[0].checkoutId
    return (
      <View className='card seat-ops'>
        <Text className='muted'>
          {quoted.map((s) => s.nickname || s.label).join('、')} 正在结账中，其他操作要先取消结账
        </Text>
        <Button
          size='mini'
          type='primary'
          onClick={() => nav.to(checkoutId ? `${ROUTES.staff.S07Checkout}?id=${checkoutId}` : ROUTES.staff.S07Checkout)}
        >
          查看结账单
        </Button>
      </View>
    )
  }
  return (
    <View className='card seat-ops'>
      <Text className='muted'>已选 {seats.length} 位：{names}</Text>
      {!op && can('ses.checkout.assist') && (
        <View className='seat-ops__buttons'>
          <Button size='mini' type='primary' loading={busy || undefined} onClick={() => checkout()}>
            结账（{seats.length} 位）
          </Button>
          <Button size='mini' onClick={() => open('leave')}>
            按离开时间结账
          </Button>
        </View>
      )}
      {!op && (
        <View className='seat-ops__buttons'>
          {one && !one.bound && can('ses.seat.bind') && (
            <Button size='mini' type='primary' onClick={bind}>
              扫会员码绑定
            </Button>
          )}
          {one && one.bound && can('ses.seat.bind') && (
            <Button size='mini' onClick={() => open('unbind')}>
              解除绑定
            </Button>
          )}
          {sameSession && seats.some((s) => s.bound) && can('ses.seat.bind') && (
            <Button size='mini' onClick={() => open('swap')}>
              调换绑定
            </Button>
          )}
          {one && (
            <Button size='mini' onClick={() => open('note')}>
              备注
            </Button>
          )}
          {one && (
            <Button
              size='mini'
              onClick={() => nav.to(`${ROUTES.staff.S10Order}?seat=${one.id}&label=${encodeURIComponent(one.nickname || one.label)}`)}
            >
              点单
            </Button>
          )}
          {can('ses.seat.correct_start') && (
            <Button size='mini' onClick={() => open('correct')}>
              修正开始时间
            </Button>
          )}
          {can('ses.seat.remove') && (
            <Button size='mini' onClick={() => open('remove')}>
              移除
            </Button>
          )}
          {allBound && can('ses.checkout.debt') && (
            <Button size='mini' onClick={() => open('debt')}>
              转欠款
            </Button>
          )}
          {noneBound && can('ses.checkout.write_off') && (
            <Button size='mini' onClick={() => open('writeoff')}>
              登记坏账
            </Button>
          )}
        </View>
      )}
      {op && (
        <View>
          <Text className='card__title'>{TITLES[op]}</Text>
          {TIMED.includes(op) && (
            <Picker mode='time' value={time} onChange={(e) => setTime(String(e.detail.value))}>
              <View className='field'>
                {op === 'correct' ? '新的开始时间' : '实际离开时间'}：{time || (op === 'leave' ? '请选择' : '此刻（可选）')}
              </View>
            </Picker>
          )}
          {(op === 'debt' || op === 'writeoff') && (
            <Text className='muted'>
              {op === 'debt' ? '按离开时间计费，生成欠款订单；顾客补缴前不能再入桌。' : '按离开时间计费，记为坏账，不计入收入。'}
            </Text>
          )}
          <Input
            className='field'
            maxlength={op === 'note' ? 20 : 200}
            placeholder={op === 'note' ? '例如：灰色外套（不要写姓名、手机号）' : '原因（必填）'}
            value={text}
            onInput={(e) => setText(e.detail.value)}
          />
          <View className='row'>
            <Button size='mini' type='primary' loading={busy || undefined} disabled={busy || undefined} onClick={submit}>
              确认
            </Button>
            <Button size='mini' onClick={() => setOp(undefined)}>
              取消
            </Button>
          </View>
        </View>
      )}
    </View>
  )
}
