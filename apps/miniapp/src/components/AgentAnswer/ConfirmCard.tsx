import { dictLabel } from '@boardgame/labels'
import { Text, View } from '@tarojs/components'
import { useState } from 'react'
import { N_, useT } from '@/i18n'
import { agt } from '@/services/agt'
import { confirmAndRun } from '@/services/agtCards'
import { errorText } from '@/services/api'

type Row = Record<string, unknown>
const s = (v: unknown) => (v === null || v === undefined ? '' : String(v))

const TITLE: Record<string, string> = {
  CALL_STAFF: N_('叫店员到本桌'),
  WISH: N_('加入我的想玩'),
  OPEN_RESERVE: N_('去预约'),
  OPEN_GAME: N_('看桌游详情'),
  CLAIM_TICKET: N_('领取工单'),
  RESHELVE: N_('登记归位')
}
const OPEN_PAGE = new Set(['OPEN_RESERVE', 'OPEN_GAME'])

type State = 'idle' | 'busy' | 'done' | 'opened' | 'cancelled' | 'error'

/**
 * 待确认卡片（S27b，store-assistant §4）：写清要做什么，用户点"确认"才执行；
 * 执行走该业务原有的接口（services/agtCards.ts），出错显示原接口的错误。
 */
export default function ConfirmCard({ data }: { data: Row }) {
  const { t } = useT()
  const [state, setState] = useState<State>('idle')
  const [error, setError] = useState('')
  const action = s(data.action)
  const id = s(data.card_id)
  const d = (data.display ?? {}) as Row

  const lines: string[] = (() => {
    switch (action) {
      case 'CALL_STAFF':
        return [t('{{table}} 桌 · {{type}}', { table: s(d.table), type: dictLabel('ops.ticket_type', s(d.type)) })]
      case 'WISH':
        return [s(d.game), t('在架 {{count}} 盒', { count: Number(d.on_shelf ?? 0) })]
      case 'OPEN_RESERVE':
        return [[s(d.date), s(d.time), d.size ? t('{{count}} 人', { count: Number(d.size) }) : ''].filter(Boolean).join(' · ') || t('在预约页选择时间和人数')]
      case 'OPEN_GAME':
        return [s(d.game)]
      case 'CLAIM_TICKET':
        return [t('{{table}} 桌 · {{type}} · 等了 {{n}} 分钟', { table: s(d.table), type: dictLabel('ops.ticket_type', s(d.type)), n: Number(d.waiting_minutes ?? 0) })]
      case 'RESHELVE':
        return [
          ...((d.copies as Row[]) ?? []).map((c) => `${s(c.code)} ${s(c.game)} → ${s(c.shelf)}`),
          ...(((d.not_waiting as string[]) ?? []).length ? [t('不在待归位里：{{codes}}', { codes: (d.not_waiting as string[]).join(t('、')) })] : [])
        ]
      default:
        return []
    }
  })()

  const confirm = async () => {
    setState('busy')
    setError('')
    try {
      setState((await confirmAndRun(id)) === 'OPENED' ? 'opened' : 'done')
    } catch (e) {
      setError(errorText(e))
      setState('error')
    }
  }
  const cancel = async () => {
    setState('busy')
    try {
      await agt.cancelCard(id)
      setState('cancelled')
    } catch (e) {
      setError(errorText(e))
      setState('error')
    }
  }

  const status: Partial<Record<State, string>> = {
    done: t('已完成'),
    opened: t('已打开页面'),
    cancelled: t('已取消')
  }
  return (
    <View className='agent-confirm'>
      <Text className='rules__conclusion'>{t(TITLE[action] ?? action)}</Text>
      {lines.map((l, i) => (
        <Text key={i} className='rules__text'>
          {l}
        </Text>
      ))}
      <Text className='muted agent-confirm__by'>{t('由助手起草，点确认后才会执行')}</Text>
      {error && <Text className='agent-confirm__error'>{error}</Text>}
      {status[state] ? (
        <Text className='agent-confirm__status'>{status[state]}</Text>
      ) : (
        <View className='agent-confirm__actions'>
          {state !== 'error' && (
            <View className='btn btn--ghost btn--small' onClick={state === 'busy' ? undefined : cancel}>
              {t('取消')}
            </View>
          )}
          <View className='btn btn--primary btn--small' onClick={state === 'busy' ? undefined : confirm}>
            {state === 'error' ? t('重试') : OPEN_PAGE.has(action) ? t('打开') : t('确认')}
          </View>
        </View>
      )}
    </View>
  )
}
