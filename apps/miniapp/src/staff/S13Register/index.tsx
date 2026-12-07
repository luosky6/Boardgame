import { Button, Input, Text, View } from '@tarojs/components'
import { useDidShow } from '@tarojs/taro'
import { useCallback, useState } from 'react'
import { nav, toast } from '@/adapters'
import '@/components/GameBlocks/index.scss'
import TitlePicker, { type PickedTitle } from '@/components/TitlePicker'
import { useSession } from '@/hooks/useSession'
import { ROUTES } from '@/routes'
import { errorText } from '@/services/api'
import { UNMET_TEXT, ops, type Registration, type RegistrationIn } from '@/services/ops'
import { clockText } from '@/services/timer'
import { usePageView } from '@/hooks/usePageView'
import MessageBell from '@/components/MessageBell'

type Kind = 'TABLE_FULL' | 'GAME_UNAVAILABLE' | 'CHURN' | 'OTHER'
const KIND_TEXT: Record<Kind, string> = { TABLE_FULL: '满桌被拒', GAME_UNAVAILABLE: '想玩的桌游没有', CHURN: '流失原因', OTHER: '其他' }
const SIZES = Array.from({ length: 12 }, (_, i) => i + 1)

/**
 * S-13 快速登记（S8b spec §5）：未满足需求（满桌被拒、想玩的桌游没有、其他）、流失原因（只由店员登记，不关联顾客）。
 * 10 分钟内可以删除自己的登记；维修登记在库存详情（S-06）。
 */
export default function S13Register() {
  usePageView('S-13')
  useSession({ staff: true })
  const [kind, setKind] = useState<Kind>('TABLE_FULL')
  const [size, setSize] = useState(2)
  const [title, setTitle] = useState<PickedTitle>()
  const [reasons, setReasons] = useState<string[]>([])
  const [reason, setReason] = useState('')
  const [note, setNote] = useState('')
  const [rows, setRows] = useState<Registration[]>([])
  const [busy, setBusy] = useState(false)

  const load = useCallback(async () => {
    try {
      setRows(await ops.registrations())
    } catch (e) {
      toast(errorText(e))
    }
  }, [])
  useDidShow(() => {
    load()
    ops
      .settings()
      .then((s) => setReasons(s.churn_reasons ?? []))
      .catch(() => undefined)
  })

  const body = (): RegistrationIn | string => {
    const n = note.trim() || null
    if (kind === 'CHURN') return reason ? { kind: 'CHURN', churn: { reason, note: n } } : '请选流失原因'
    if (kind === 'TABLE_FULL') return { kind: 'UNMET', unmet: { kind, party_size: size, note: n } }
    if (kind === 'GAME_UNAVAILABLE') return title ? { kind: 'UNMET', unmet: { kind, title_id: title.id, note: n } } : '请选想玩的桌游'
    return n ? { kind: 'UNMET', unmet: { kind, note: n } } : '其他类请写备注'
  }

  const submit = async () => {
    const b = body()
    if (typeof b === 'string') return toast(b)
    setBusy(true)
    try {
      await ops.register(b)
      toast('已登记')
      setNote('')
      setTitle(undefined)
      await load()
    } catch (e) {
      toast(errorText(e))
    } finally {
      setBusy(false)
    }
  }

  const remove = async (r: Registration) => {
    try {
      await ops.unregister(r.kind, r.id)
      toast('已删除')
      await load()
    } catch (e) {
      toast(errorText(e))
    }
  }

  return (
    <View className='page'>
      <MessageBell />
      <Text className='page__title'>快速登记</Text>
      <View className='seg seg--dark'>
        {(Object.keys(KIND_TEXT) as Kind[]).map((k) => (
          <Text key={k} className={`seg__item ${kind === k ? 'seg__item--active' : ''}`} onClick={() => setKind(k)}>
            {KIND_TEXT[k]}
          </Text>
        ))}
      </View>
      <View className='list'>
        {kind === 'TABLE_FULL' && (
          <View className='list__row'>
            <Text className='list__main list__title'>几位客人</Text>
            <View className='stepper'>
              <Text className='stepper__btn' onClick={() => setSize(Math.max(1, size - 1))}>
                −
              </Text>
              <Text className='stepper__value'>{size}</Text>
              <Text className='stepper__btn stepper__btn--plus' onClick={() => setSize(Math.min(SIZES.length, size + 1))}>
                +
              </Text>
            </View>
          </View>
        )}
        {kind === 'GAME_UNAVAILABLE' && (
          <View className='list__row'>
            <View className='list__main'>
              <TitlePicker value={title} onChange={setTitle} placeholder='搜想玩的作品' />
            </View>
          </View>
        )}
        {kind === 'CHURN' && (
          <View className='list__row'>
            <View className='chips' style={{ marginTop: 0 }}>
              {reasons.map((r) => (
                <Text key={r} className={`chip ${reason === r ? 'chip--on' : ''}`} onClick={() => setReason(r)}>
                  {r}
                </Text>
              ))}
            </View>
          </View>
        )}
        <View className='list__row'>
          <Input
            className='field'
            style={{ flex: 1, margin: 0 }}
            placeholder={kind === 'OTHER' ? '写清楚情况（必填，不要写个人资料）' : '备注（可不填，不要写个人资料）'}
            maxlength={100}
            value={note}
            onInput={(e) => setNote(e.detail.value)}
          />
        </View>
      </View>
      <Button type='primary' disabled={busy || undefined} onClick={submit}>
        登记
      </Button>
      <View className='group'>
        <Text>今天的登记 · 10 分钟内可删除自己的</Text>
        <Text className='muted' onClick={() => nav.to(ROUTES.staff.S05Games)}>
          维修登记 → 桌游
        </Text>
      </View>
      <View className='list'>
        {rows.length === 0 && (
          <View className='list__row'>
            <Text className='muted'>今天还没有登记</Text>
          </View>
        )}
        {rows.map((r) => (
          <View key={r.id} className='list__row'>
            <View className='list__main'>
              <Text className='list__title'>
                {r.kind === 'CHURN' ? `流失原因 · ${r.sub_kind}` : UNMET_TEXT[r.sub_kind as keyof typeof UNMET_TEXT]}
                {r.party_size ? ` · ${r.party_size} 位` : ''}
                {r.title_name ? ` · ${r.title_name}` : ''}
              </Text>
              <Text className='muted'>
                {clockText(r.created_at)} · {r.source === 'USER' ? '顾客点"想玩"' : (r.staff_name ?? '店员')}
                {r.note ? ` · ${r.note}` : ''}
              </Text>
            </View>
            {r.deletable && (
              <Text className='btn btn--ghost btn--small' onClick={() => remove(r)}>
                删除
              </Text>
            )}
          </View>
        ))}
      </View>
      <Text className='btn btn--ghost' onClick={() => nav.backOr(ROUTES.staff.S09More)}>
        返回
      </Text>
    </View>
  )
}
