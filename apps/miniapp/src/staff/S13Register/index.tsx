import { UNMET_KIND } from '@boardgame/labels'
import { Button, Input, Text, View } from '@tarojs/components'
import { useDidShow } from '@tarojs/taro'
import { useCallback, useState } from 'react'
import { nav, toast } from '@/adapters'
import '@/components/GameBlocks/index.scss'
import TitlePicker, { type PickedTitle } from '@/components/TitlePicker'
import { N_, tt, useT } from '@/i18n'
import { useSession } from '@/hooks/useSession'
import { ROUTES } from '@/routes'
import { errorText } from '@/services/api'
import { UNMET_TEXT, ops, type Registration, type RegistrationIn } from '@/services/ops'
import { clockText } from '@/services/timer'
import { usePageView } from '@/hooks/usePageView'
import './index.scss'

type Kind = 'TABLE_FULL' | 'GAME_UNAVAILABLE' | 'CHURN' | 'OTHER'
// 流失原因是本页自己的分类；其余是未满足需求的类型，中文名统一取 @boardgame/labels
const KIND_TEXT: Record<Kind, string> = {
  TABLE_FULL: UNMET_KIND.TABLE_FULL,
  GAME_UNAVAILABLE: UNMET_KIND.GAME_UNAVAILABLE,
  CHURN: N_('流失原因'),
  OTHER: UNMET_KIND.OTHER
}
const SIZES = Array.from({ length: 12 }, (_, i) => i + 1)

/**
 * S-13 快速登记（S8b spec §5）：未满足需求（满桌被拒、想玩的桌游没有、其他）、流失原因（只由店员登记，不关联顾客）。
 * 登记后在规定分钟数内（行上的 delete_minutes，店长可配置，0 = 不能删）可以删除自己的登记；维修登记在库存详情（S-06）。
 */
export default function S13Register() {
  usePageView('S-13')
  const { t } = useT()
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
    if (kind === 'CHURN') return reason ? { kind: 'CHURN', churn: { reason, note: n } } : t('请选流失原因')
    if (kind === 'TABLE_FULL') return { kind: 'UNMET', unmet: { kind, party_size: size, note: n } }
    if (kind === 'GAME_UNAVAILABLE') return title ? { kind: 'UNMET', unmet: { kind, title_id: title.id, note: n } } : t('请选想玩的桌游')
    return n ? { kind: 'UNMET', unmet: { kind, note: n } } : t('其他类请写备注')
  }

  const submit = async () => {
    const b = body()
    if (typeof b === 'string') return toast(b)
    setBusy(true)
    try {
      await ops.register(b)
      toast(t('已登记'))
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
      toast(t('已删除'))
      await load()
    } catch (e) {
      toast(errorText(e))
    }
  }

  return (
    <View className='page s13'>
      {/* 定稿 S-13：四种登记是 2×2 的大按钮，选中深色 */}
      <View className='kind-grid'>
        {(Object.keys(KIND_TEXT) as Kind[]).map((k) => (
          <Text key={k} className={`kind-grid__item ${kind === k ? 'kind-grid__item--on' : ''}`} onClick={() => setKind(k)}>
            {t(KIND_TEXT[k])}
          </Text>
        ))}
      </View>
      {kind !== 'OTHER' && (
        <View className='list'>
          {kind === 'TABLE_FULL' && (
            <View className='list__row s13__count'>
              <Text className='list__main list__title'>{t('几位客人')}</Text>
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
                <TitlePicker value={title} onChange={setTitle} placeholder={t('搜想玩的作品')} />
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
        </View>
      )}
      <Input
        className='s13__note'
        placeholder={kind === 'OTHER' ? t('写清楚情况（必填，不要写个人资料）') : t('备注（可不填，不要写个人资料）')}
        maxlength={100}
        value={note}
        onInput={(e) => setNote(e.detail.value)}
      />
      <Button type='primary' disabled={busy || undefined} onClick={submit}>
        {t('登记')}
      </Button>
      <View className='group'>
        <Text className='s13__gtitle'>{t('今天的登记')}</Text>
        <View className='s13__ghint'>
          <Text>{rows.length === 0 ? '' : rows[0].delete_minutes > 0 ? t('{{count}} 分钟内可删除自己的', { count: rows[0].delete_minutes }) : t('登记后不能删除')}</Text>
          <Text onClick={() => nav.to(ROUTES.staff.S05Games)}>{t('维修登记 → 桌游')}</Text>
        </View>
      </View>
      <View className='list'>
        {rows.length === 0 && (
          <View className='list__row'>
            <Text className='muted'>{t('今天还没有登记')}</Text>
          </View>
        )}
        {rows.map((r) => (
          <View key={r.id} className='list__row'>
            <View className='list__main'>
              <Text className='list__title'>
                {r.kind === 'CHURN' ? `${t('流失原因')} · ${r.sub_kind}` : t(UNMET_TEXT[r.sub_kind as keyof typeof UNMET_TEXT])}
                {r.party_size ? ` · ${t('{{count}} 位', { count: r.party_size })}` : ''}
                {r.title_name ? ` · ${r.title_name}` : ''}
              </Text>
              <Text className='muted'>
                {clockText(r.created_at)} · {r.source === 'USER' ? t('顾客点"想玩"') : (r.staff_name ? tt(r.staff_name) : t('店员'))}
                {r.note ? ` · ${r.note}` : ''}
              </Text>
            </View>
            {r.deletable && (
              <Text className='btn btn--ghost btn--small' onClick={() => remove(r)}>
                {t('删除')}
              </Text>
            )}
          </View>
        ))}
      </View>
    </View>
  )
}
