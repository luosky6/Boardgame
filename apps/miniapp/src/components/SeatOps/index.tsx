import { Button, Input, Picker, Text, View } from '@tarojs/components'
import { useState } from 'react'
import { confirm, nav, scan, toast, track } from '@/adapters'
import { N_, useT } from '@/i18n'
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
  /** 移到别桌：由页面接着选目标桌 */
  onMove?: () => void
  /** 接着多选几位 */
  onMore?: () => void
}

type Op = 'unbind' | 'swap' | 'note' | 'correct' | 'remove' | 'leave' | 'debt' | 'writeoff'

const TITLES: Record<Op, string> = {
  unbind: N_('解除绑定'),
  swap: N_('调换绑定'),
  note: N_('备注'),
  correct: N_('修正开始时间'),
  remove: N_('移除'),
  leave: N_('按实际离开时间结账'),
  debt: N_('代结账转欠款'),
  writeoff: N_('登记坏账')
}

/** 需要选离开时间的操作（不选 = 此刻） */
const TIMED: Op[] = ['correct', 'leave', 'debt', 'writeoff']

/**
 * 选中玩家后的操作（S-01 桌况、S-03 会话详情的操作菜单共用）：绑定、解除 / 调换绑定、备注、修正开始时间、移除。
 * 需原因的操作都在这里填原因；扫会员码后先确认再提交（硬性规则 7）。
 */
export default function SeatOps({ seats, can, offset, onDone, onMove, onMore }: Props) {
  const { t } = useT()
  const [op, setOp] = useState<Op>()
  const [text, setText] = useState('')
  const [time, setTime] = useState('')
  const [busy, setBusy] = useState(false)
  const one = seats.length === 1 ? seats[0] : undefined
  const sameSession = seats.length === 2 && seats[0].sessionId === seats[1].sessionId
  const names = seats.map((s) => s.nickname || s.label).join(t('、'))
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
    if (!(await confirm(t('绑定会员'), t('确认把顾客绑定到 {{label}}？', { label: one.label })))) return
    await run(() => ses.bind(one.id, result.value), t('已绑定'))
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
    if (!(await confirm(t('会员价按付款人算'), t('要扫付款人的会员码吗？不扫则按每位玩家本人的会员卡计算。')))) return undefined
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
    if (op !== 'note' && !reason) return toast(t('请填写原因'))
    if (op === 'unbind' && one) return run(() => ses.unbind(one.id, reason), t('已解除绑定'))
    if (op === 'swap') return run(() => ses.swap(seats[0].id, seats[1].id, reason), t('已调换'))
    if (op === 'note' && one) return run(() => ses.note(one.id, reason), t('已保存备注'))
    if (op === 'remove')
      return run(() => ses.remove(seats.map((s) => s.id), reason), t('已移除'))
    if (op === 'leave') {
      if (!time) return toast(t('请选择离开时间'))
      return checkout({ at: endIso() as string, reason })
    }
    if (op === 'debt') return run(() => ses.debt(ids(), reason, endIso()), t('已转欠款'))
    if (op === 'writeoff') return run(() => ses.writeOff(ids(), reason, endIso()), t('已登记坏账'))
    if (op === 'correct') {
      if (!time) return toast(t('请选择开始时间'))
      const iso = timeToIso(time, Date.now() + offset)
      return run(() => ses.correctStart(seats.map((s) => s.id), iso, reason), t('已修正'))
    }
  }

  if (!seats.length) return null
  if (quoted.length) {
    const checkoutId = quoted[0].checkoutId
    return (
      <View className='card seat-ops'>
        <Text className='muted'>
          {t('{{names}} 正在结账中，其他操作要先取消结账', { names: quoted.map((s) => s.nickname || s.label).join(t('、')) })}
        </Text>
        <Button
          size='mini'
          type='primary'
          onClick={() => nav.to(checkoutId ? `${ROUTES.staff.S07Checkout}?id=${checkoutId}` : ROUTES.staff.S07Checkout)}
        >
          {t('查看结账单')}
        </Button>
      </View>
    )
  }
  return (
    <View className='card seat-ops'>
      <Text className='muted'>{t('已选 {{n}} 位：{{names}}', { n: seats.length, names })}</Text>
      {!op && can('ses.checkout.assist') && (
        <View className='seat-ops__buttons'>
          <Button size='mini' type='primary' loading={busy || undefined} onClick={() => checkout()}>
            {t('结账（{{n}} 位）', { n: seats.length })}
          </Button>
          <Button size='mini' onClick={() => open('leave')}>
            {t('按离开时间结账')}
          </Button>
        </View>
      )}
      {!op && (
        <View className='seat-ops__buttons'>
          {onMove && can('ses.seats.move') && (
            <Button size='mini' onClick={onMove}>
              {t('移到别桌')}
            </Button>
          )}
          {one && !one.bound && can('ses.seat.bind') && (
            <Button size='mini' type='primary' onClick={bind}>
              {t('扫会员码绑定')}
            </Button>
          )}
          {one && one.bound && can('ses.seat.bind') && (
            <Button size='mini' onClick={() => open('unbind')}>
              {t('解除绑定')}
            </Button>
          )}
          {sameSession && seats.some((s) => s.bound) && can('ses.seat.bind') && (
            <Button size='mini' onClick={() => open('swap')}>
              {t('调换绑定')}
            </Button>
          )}
          {one && (
            <Button size='mini' onClick={() => open('note')}>
              {t('备注')}
            </Button>
          )}
          {one && (
            <Button
              size='mini'
              onClick={() => nav.to(`${ROUTES.staff.S10Order}?seat=${one.id}&label=${encodeURIComponent(one.nickname || one.label)}`)}
            >
              {t('点单')}
            </Button>
          )}
          {can('ses.seat.correct_start') && (
            <Button size='mini' onClick={() => open('correct')}>
              {t('修正开始时间')}
            </Button>
          )}
          {can('ses.seat.remove') && (
            <Button size='mini' onClick={() => open('remove')}>
              {t('移除')}
            </Button>
          )}
          {allBound && can('ses.checkout.debt') && (
            <Button size='mini' onClick={() => open('debt')}>
              {t('转欠款')}
            </Button>
          )}
          {noneBound && can('ses.checkout.write_off') && (
            <Button size='mini' onClick={() => open('writeoff')}>
              {t('登记坏账')}
            </Button>
          )}
          {onMore && (
            <Button size='mini' onClick={onMore}>
              {t('再选几位')}
            </Button>
          )}
        </View>
      )}
      {op && (
        <View>
          <Text className='card__title'>{t(TITLES[op])}</Text>
          {TIMED.includes(op) && (
            <Picker mode='time' value={time} onChange={(e) => setTime(String(e.detail.value))}>
              <View className='field'>
                {t('{{label}}：{{value}}', {
                  label: op === 'correct' ? t('新的开始时间') : t('实际离开时间'),
                  value: time || (op === 'leave' ? t('请选择') : t('此刻（可选）'))
                })}
              </View>
            </Picker>
          )}
          {(op === 'debt' || op === 'writeoff') && (
            <Text className='muted'>
              {op === 'debt' ? t('按离开时间计费，生成欠款订单；顾客补缴前不能再入桌。') : t('按离开时间计费，记为坏账，不计入收入。')}
            </Text>
          )}
          <Input
            className='field'
            maxlength={op === 'note' ? 20 : 200}
            placeholder={op === 'note' ? t('例如：灰色外套（不要写姓名、手机号）') : t('原因（必填）')}
            value={text}
            onInput={(e) => setText(e.detail.value)}
          />
          <View className='row'>
            <Button size='mini' type='primary' loading={busy || undefined} disabled={busy || undefined} onClick={submit}>
              {t('确认')}
            </Button>
            <Button size='mini' onClick={() => setOp(undefined)}>
              {t('取消')}
            </Button>
          </View>
        </View>
      )}
    </View>
  )
}
