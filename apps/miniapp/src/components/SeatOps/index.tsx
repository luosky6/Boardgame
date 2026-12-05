import { Button, Input, Picker, Text, View } from '@tarojs/components'
import { useState } from 'react'
import { confirm, scan, toast } from '@/adapters'
import { errorText } from '@/services/api'
import { ses } from '@/services/ses'
import { clockText, timeToIso } from '@/services/timer'

export interface OpSeat {
  id: string
  label: string
  nickname?: string | null
  bound: boolean
  sessionId: string
  startedAt: string
}

interface Props {
  seats: OpSeat[]
  can: (perm: string) => boolean
  /** 服务端时间 − 本机时间 */
  offset: number
  onDone: () => void
}

type Op = 'unbind' | 'swap' | 'note' | 'correct' | 'remove'

const TITLES: Record<Op, string> = {
  unbind: '解除绑定',
  swap: '调换绑定',
  note: '备注',
  correct: '修正开始时间',
  remove: '移除'
}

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

  const submit = () => {
    const reason = text.trim()
    if (op !== 'note' && !reason) return toast('请填写原因')
    if (op === 'unbind' && one) return run(() => ses.unbind(one.id, reason), '已解除绑定')
    if (op === 'swap') return run(() => ses.swap(seats[0].id, seats[1].id, reason), '已调换')
    if (op === 'note' && one) return run(() => ses.note(one.id, reason), '已保存备注')
    if (op === 'remove')
      return run(() => ses.remove(seats.map((s) => s.id), reason), '已移除')
    if (op === 'correct') {
      if (!time) return toast('请选择开始时间')
      const iso = timeToIso(time, Date.now() + offset)
      return run(() => ses.correctStart(seats.map((s) => s.id), iso, reason), '已修正')
    }
  }

  if (!seats.length) return null
  return (
    <View className='card seat-ops'>
      <Text className='muted'>已选 {seats.length} 位：{names}</Text>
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
        </View>
      )}
      {op && (
        <View>
          <Text className='card__title'>{TITLES[op]}</Text>
          {op === 'correct' && (
            <Picker mode='time' value={time} onChange={(e) => setTime(String(e.detail.value))}>
              <View className='field'>新的开始时间：{time || '请选择'}</View>
            </Picker>
          )}
          <Input
            className='field'
            maxlength={op === 'note' ? 20 : 200}
            placeholder={op === 'note' ? '例如：灰色外套（不要写姓名、手机号）' : '原因（必填）'}
            value={text}
            onInput={(e) => setText(e.detail.value)}
          />
          <View className='row'>
            <Button size='mini' type='primary' loading={busy} disabled={busy} onClick={submit}>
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
