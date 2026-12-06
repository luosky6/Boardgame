import { Button, Input, Text, View } from '@tarojs/components'
import { useDidShow } from '@tarojs/taro'
import { useCallback, useState } from 'react'
import { confirm, nav, toast, track } from '@/adapters'
import '@/components/GameBlocks/index.scss'
import { useSession } from '@/hooks/useSession'
import { ROUTES } from '@/routes'
import { errorText } from '@/services/api'
import { yuan } from '@/services/money'
import { useRealtime } from '@/services/notices'
import { EXCEPTION_TEXT, TICKET_STATUS, TICKET_TEXT, ops, type Handover, type HandoverSummary } from '@/services/ops'
import { clockText, dayText } from '@/services/timer'
import { usePageView } from '@/hooks/usePageView'

function Summary({ s }: { s: HandoverSummary }) {
  return (
    <View>
      <View className='muted'>
        未完成工单 {s.tickets.length} · 打开中异常 {s.exceptions.length} · 没勾的检查项 {s.checklist.length}
      </View>
      {s.tickets.map((t) => (
        <View key={t.id} className='muted'>
          · {t.table_code ? `${t.table_code} ` : ''}
          {TICKET_TEXT[t.type]}（{TICKET_STATUS[t.status]}
          {t.assignee_name ? `，${t.assignee_name}` : ''}）
        </View>
      ))}
      {s.exceptions.map((e) => (
        <View key={e.id} className='muted'>
          · 异常：{e.table_code ? `${e.table_code} ` : ''}
          {EXCEPTION_TEXT[e.type]}
          {e.amount_fen != null ? ` ${yuan(e.amount_fen)}` : ''}
        </View>
      ))}
      {s.checklist.map((c, i) => (
        <View key={i} className='muted'>
          · 检查：{c.template_name} - {c.text}
        </View>
      ))}
    </View>
  )
}

/**
 * S-12 交接班（S8b spec §4）：不排班、不打卡。交班人看系统汇总、写备注后交班；
 * 另一位店员确认接班，交班人手上处理中的工单转给接班人。全店同时只有一条待接班。
 */
export default function S12Handover() {
  usePageView('S-12')
  useSession({ staff: true })
  const [list, setList] = useState<Handover[]>([])
  const [preview, setPreview] = useState<HandoverSummary>()
  const [note, setNote] = useState('')
  const [busy, setBusy] = useState(false)

  const load = useCallback(async () => {
    try {
      const [l, p] = await Promise.all([ops.handovers(), ops.handoverPreview()])
      setList(l)
      setPreview(p)
    } catch (e) {
      toast(errorText(e))
    }
  }, [])
  useDidShow(load)
  useRealtime(['handover', 'tickets', 'exceptions'], load)

  const run = async (fn: () => Promise<unknown>, done: string) => {
    setBusy(true)
    try {
      await fn()
      toast(done)
      setNote('')
      await load()
    } catch (e) {
      toast(errorText(e))
    } finally {
      setBusy(false)
    }
  }

  const pending = list.find((h) => h.status === 'PENDING')
  const history = list.filter((h) => h.status !== 'PENDING')

  return (
    <View className='page'>
      <Text className='page__title'>交接班</Text>
      {pending ? (
        <View className='card'>
          <View className='row'>
            <Text className='card__title'>{pending.from_name} 交班，等待接班</Text>
            <Text className='muted'>{clockText(pending.created_at)}</Text>
          </View>
          {pending.note && <View>交班备注：{pending.note}</View>}
          <Summary s={pending.summary} />
          <View className='row'>
            {pending.mine ? (
              <Button size='mini' disabled={busy || undefined} onClick={() => run(() => ops.cancelHandover(pending.id), '已撤回')}>
                撤回交班
              </Button>
            ) : (
              <Button
                size='mini'
                type='primary'
                disabled={busy || undefined}
                onClick={async () => {
                  if (await confirm('确认接班', `接班后 ${pending.from_name} 手上处理中的工单会转给你。`)) run(() => ops.acknowledge(pending.id), '已接班')
                }}
              >
                确认接班
              </Button>
            )}
          </View>
        </View>
      ) : (
        <View className='card'>
          <Text className='card__title'>我要交班</Text>
          {preview && <Summary s={preview} />}
          <Input
            className='field'
            placeholder='交班备注（最多 200 字，不要写个人资料）'
            maxlength={200}
            value={note}
            onInput={(e) => setNote(e.detail.value)}
          />
          <Button type='primary' disabled={busy || undefined} onClick={() => (track.track('staff_action', { action: 'handover' }), run(() => ops.handOver(note.trim()), '已交班，等待接班'))}>
            交班
          </Button>
        </View>
      )}
      <Text className='card__title'>最近 7 天</Text>
      {history.length === 0 && (
        <View className='card center muted'>
          <Text>还没有交接记录</Text>
        </View>
      )}
      {history.map((h) => (
        <View key={h.id} className='card'>
          <View className='row'>
            <Text>
              {h.from_name} → {h.status === 'ACKNOWLEDGED' ? h.to_name : '（已撤回）'}
            </Text>
            <Text className='muted'>
              {dayText(h.created_at)} {clockText(h.created_at)}
            </Text>
          </View>
          {h.note && <View className='muted'>备注：{h.note}</View>}
          <View className='muted'>
            交班时：工单 {h.summary.tickets.length} · 异常 {h.summary.exceptions.length} · 检查项 {h.summary.checklist.length}
          </View>
        </View>
      ))}
      <View className='actions'>
        <Button onClick={() => nav.backOr(ROUTES.staff.S09More)}>返回</Button>
      </View>
    </View>
  )
}
