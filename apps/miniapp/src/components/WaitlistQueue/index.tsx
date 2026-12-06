import { Button, Input, Text, View } from '@tarojs/components'
import { useCallback, useEffect, useState } from 'react'
import { toast } from '@/adapters'
import { errorText } from '@/services/api'
import { useRealtime } from '@/services/notices'
import { WAITLIST_ACTIVE, WAITLIST_END, WAITLIST_STATUS, waitlist, type WaitlistTicket } from '@/services/rsv'
import { clockText } from '@/services/timer'

interface Props {
  /** 队列变化时告诉父页面（分页上的数量） */
  onCount?: (n: number) => void
}

/**
 * S-10 的等位分页（S12a spec §4.3）：今天的队列；代客取号；叫号 / 再次叫号、入座、过号、取消（填原因）。
 * 顾客取号的只显示会员编号。订阅实时信号 waitlist。
 */
export default function WaitlistQueue({ onCount }: Props) {
  const [items, setItems] = useState<WaitlistTicket[]>([])
  const [taking, setTaking] = useState(false)
  const [size, setSize] = useState(2)
  const [note, setNote] = useState('')
  const [cancelling, setCancelling] = useState<string>()
  const [reason, setReason] = useState('')
  const [busy, setBusy] = useState(false)

  const load = useCallback(async () => {
    try {
      const rows = await waitlist.queue()
      setItems(rows)
      onCount?.(rows.filter(WAITLIST_ACTIVE).length)
    } catch (e) {
      toast(errorText(e))
    }
  }, [onCount])
  useEffect(() => {
    load()
  }, [load])
  useRealtime(['waitlist'], load)

  const run = async (fn: () => Promise<unknown>, done: string) => {
    setBusy(true)
    try {
      await fn()
      toast(done)
      setTaking(false)
      setCancelling(undefined)
      setReason('')
      setNote('')
      await load()
    } catch (e) {
      toast(errorText(e))
    } finally {
      setBusy(false)
    }
  }

  const active = items.filter(WAITLIST_ACTIVE)
  const ended = items.filter((t) => !WAITLIST_ACTIVE(t))

  const row = (t: WaitlistTicket) => (
    <View key={t.id} className='card'>
      <View className='row'>
        <Text className='card__title'>
          {t.number} 号 · {t.party_size} 人
        </Text>
        <Text className={t.status === 'CALLED' ? 'error' : 'muted'}>{WAITLIST_STATUS[t.status]}</Text>
      </View>
      <Text className='muted'>
        {t.by_staff ? '店员代取' : `顾客 ${t.user_code ?? ''}`} · {clockText(t.created_at)} 取号
        {t.status === 'CALLED' && t.call_deadline_at ? ` · ${clockText(t.call_deadline_at)} 前到` : ''}
        {t.ended_at ? ` · ${clockText(t.ended_at)} ${WAITLIST_END[t.end_reason ?? ''] ?? ''}` : ''}
      </Text>
      {t.note && <Text className='muted'>备注：{t.note}</Text>}
      {WAITLIST_ACTIVE(t) && cancelling !== t.id && (
        <View className='row'>
          <Button size='mini' type='primary' disabled={busy || undefined} onClick={() => run(() => waitlist.call(t.id), '已叫号')}>
            {t.status === 'CALLED' ? '再次叫号' : '叫号'}
          </Button>
          <Button size='mini' disabled={busy || undefined} onClick={() => run(() => waitlist.seat(t.id), '已入座')}>
            入座
          </Button>
          {t.status === 'CALLED' && (
            <Button size='mini' disabled={busy || undefined} onClick={() => run(() => waitlist.skip(t.id), '已过号')}>
              过号
            </Button>
          )}
          <Button size='mini' onClick={() => (setCancelling(t.id), setReason(''))}>
            取消
          </Button>
        </View>
      )}
      {cancelling === t.id && (
        <View>
          <Input className='field' placeholder='取消原因（必填）' maxlength={200} value={reason} onInput={(e) => setReason(e.detail.value)} />
          <View className='row'>
            <Button size='mini' type='warn' disabled={busy || !reason.trim() || undefined} onClick={() => run(() => waitlist.cancel(t.id, reason.trim()), '已取消')}>
              确认取消
            </Button>
            <Button size='mini' onClick={() => setCancelling(undefined)}>
              返回
            </Button>
          </View>
        </View>
      )}
    </View>
  )

  return (
    <View>
      {!taking ? (
        <Button size='mini' type='primary' onClick={() => setTaking(true)}>
          代客取号
        </Button>
      ) : (
        <View className='card'>
          <View className='row'>
            <Text>人数</Text>
            <View className='row'>
              <Button size='mini' onClick={() => setSize(Math.max(1, size - 1))}>
                −
              </Button>
              <Text>{size}</Text>
              <Button size='mini' onClick={() => setSize(Math.min(20, size + 1))}>
                +
              </Button>
            </View>
          </View>
          <Input className='field' placeholder='备注，例如"窗边两位"（不要写手机号、姓名）' maxlength={32} value={note} onInput={(e) => setNote(e.detail.value)} />
          <View className='row'>
            <Button size='mini' type='primary' disabled={busy || undefined} onClick={() => run(() => waitlist.staffTake(size, note.trim()), '已取号')}>
              确认取号
            </Button>
            <Button size='mini' onClick={() => setTaking(false)}>
              返回
            </Button>
          </View>
        </View>
      )}
      {active.length === 0 && (
        <View className='card center muted'>
          <Text>现在没有人在等位</Text>
        </View>
      )}
      {active.map(row)}
      {ended.length > 0 && <Text className='muted'>今天已结束</Text>}
      {ended.map(row)}
    </View>
  )
}
