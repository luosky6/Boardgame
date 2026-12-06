import { Button, Input, Picker, Text, View } from '@tarojs/components'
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
      <Text className='page__title'>快速登记</Text>
      <View className='card'>
        <View className='chips'>
          {(Object.keys(KIND_TEXT) as Kind[]).map((k) => (
            <Text key={k} className={`chip ${kind === k ? 'chip--on' : ''}`} onClick={() => setKind(k)}>
              {KIND_TEXT[k]}
            </Text>
          ))}
        </View>
        {kind === 'TABLE_FULL' && (
          <Picker mode='selector' range={SIZES.map((n) => `${n} 人`)} value={size - 1} onChange={(e) => setSize(Number(e.detail.value) + 1)}>
            <View className='row'>
              <Text>几位客人</Text>
              <Text>{size} 人 ›</Text>
            </View>
          </Picker>
        )}
        {kind === 'GAME_UNAVAILABLE' && <TitlePicker value={title} onChange={setTitle} placeholder='搜想玩的作品' />}
        {kind === 'CHURN' && (
          <View className='chips'>
            {reasons.map((r) => (
              <Text key={r} className={`chip ${reason === r ? 'chip--on' : ''}`} onClick={() => setReason(r)}>
                {r}
              </Text>
            ))}
          </View>
        )}
        <Input
          className='field'
          placeholder={kind === 'OTHER' ? '写清楚情况（必填，不要写个人资料）' : '备注（可不填，不要写个人资料）'}
          maxlength={100}
          value={note}
          onInput={(e) => setNote(e.detail.value)}
        />
        <Button type='primary' disabled={busy || undefined} onClick={submit}>
          登记
        </Button>
      </View>
      <View className='row'>
        <Text className='card__title'>今天的登记</Text>
        <Text className='muted' onClick={() => nav.to(ROUTES.staff.S05Games)}>
          维修登记 → 桌游
        </Text>
      </View>
      {rows.length === 0 && (
        <View className='card center muted'>
          <Text>今天还没有登记</Text>
        </View>
      )}
      {rows.map((r) => (
        <View key={r.id} className='card'>
          <View className='row'>
            <Text>
              {r.kind === 'CHURN' ? `流失：${r.sub_kind}` : UNMET_TEXT[r.sub_kind as keyof typeof UNMET_TEXT]}
              {r.party_size ? ` · ${r.party_size} 人` : ''}
              {r.title_name ? ` · ${r.title_name}` : ''}
            </Text>
            <Text className='muted'>{clockText(r.created_at)}</Text>
          </View>
          <View className='muted'>
            {r.source === 'USER' ? '顾客点"想玩"' : (r.staff_name ?? '店员')}
            {r.note ? ` · ${r.note}` : ''}
          </View>
          {r.deletable && (
            <Button size='mini' onClick={() => remove(r)}>
              删除
            </Button>
          )}
        </View>
      ))}
      <View className='actions'>
        <Button onClick={() => nav.backOr(ROUTES.staff.S09More)}>返回</Button>
      </View>
    </View>
  )
}
