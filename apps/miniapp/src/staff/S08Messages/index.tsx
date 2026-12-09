import { Button, Input, Picker, Text, View } from '@tarojs/components'
import { useDidShow, useRouter } from '@tarojs/taro'
import { useCallback, useState } from 'react'
import { nav, toast, track } from '@/adapters'
import '@/components/GameBlocks/index.scss'
import { useSession } from '@/hooks/useSession'
import TitlePicker, { type PickedTitle } from '@/components/TitlePicker'
import { ROUTES } from '@/routes'
import { call, errorText } from '@/services/api'
import { yuan } from '@/services/money'
import { notices, useRealtime } from '@/services/notices'
import { EXCEPTION_TEXT, STAFF_TYPES, TICKET_STATUS, TICKET_TEXT, ops, type ExceptionCase, type Ticket, type TicketType } from '@/services/ops'
import { ses } from '@/services/ses'
import { clockText } from '@/services/timer'
import { usePageView } from '@/hooks/usePageView'
import './index.scss'

type Tab = 'tickets' | 'exceptions'
type View_ = 'open' | 'mine' | 'all'
type ExcView = 'open' | 'recent'

interface StaffChoice {
  id: string
  name: string
}

const TEACH_TYPES: TicketType[] = ['TEACH', 'RULES']
const PLAYER_OPTIONS = ['不填', ...Array.from({ length: 12 }, (_, i) => `${i + 1} 人`)]

const VIEW_TEXT: Record<View_, string> = { open: '待领取', mine: '我的', all: '今天全部' }

/**
 * S-08 消息中心（S8a spec §8）：工单分页（待领取 / 我的 / 今天全部；新建；领取、放弃、完成、取消、店长指派），
 * 异常分页（打开中 / 最近关闭；关闭填原因）。打开即把站内通知标为已读；收到实时信号自动刷新。
 */
export default function S08Messages() {
  usePageView('S-08')
  const { can } = useSession({ staff: true })
  // 店长模式 M-01 的异常卡片带 ?tab=exceptions 直接打开异常页（S20）
  const { params } = useRouter()
  const [tab, setTab] = useState<Tab>(params.tab === 'exceptions' ? 'exceptions' : 'tickets')
  const [view, setView] = useState<View_>('open')
  const [excView, setExcView] = useState<ExcView>('open')
  const [tickets, setTickets] = useState<Ticket[]>([])
  const [cases, setCases] = useState<ExceptionCase[]>([])
  const [busy, setBusy] = useState(false)
  const [creating, setCreating] = useState(false)
  const [newType, setNewType] = useState<TicketType>('OTHER')
  const [tables, setTables] = useState<{ id: string; code: string }[]>([])
  const [newTable, setNewTable] = useState('')
  const [newNote, setNewNote] = useState('')
  const [reasonFor, setReasonFor] = useState<string>()
  const [reason, setReason] = useState('')
  const [staff, setStaff] = useState<StaffChoice[]>([])
  const [teachFor, setTeachFor] = useState<string>()
  const [teachTitle, setTeachTitle] = useState<PickedTitle>()
  const [teachPlayers, setTeachPlayers] = useState(0)

  const loadTickets = useCallback(async (v: View_) => {
    try {
      setTickets(await ops.tickets(v))
    } catch (e) {
      toast(errorText(e))
    }
  }, [])
  const loadCases = useCallback(async (v: ExcView) => {
    try {
      setCases(await ops.exceptions(v))
    } catch {
      setCases([])
    }
  }, [])

  useDidShow(() => {
    loadTickets(view)
    loadCases(excView)
    notices.read().catch(() => undefined)
    ses
      .board()
      .then((b) => setTables(b.tables.map((t) => ({ id: t.table_id, code: t.code }))))
      .catch(() => undefined)
    call<{ id: string; display_name: string; status: string }[]>('/api/v1/iam/staff')
      .then((rows) => setStaff(rows.filter((s) => s.status === 'ACTIVE').map((s) => ({ id: s.id, name: s.display_name }))))
      .catch(() => setStaff([]))
  })
  useRealtime(['tickets', 'exceptions', 'notifications'], () => {
    loadTickets(view)
    loadCases(excView)
    notices.read().catch(() => undefined)
  })

  const run = async (fn: () => Promise<unknown>, done: string) => {
    setBusy(true)
    try {
      await fn()
      toast(done)
      setReasonFor(undefined)
      setReason('')
      setTeachFor(undefined)
      setTeachTitle(undefined)
      setTeachPlayers(0)
      await Promise.all([loadTickets(view), loadCases(excView)])
    } catch (e) {
      toast(errorText(e))
    } finally {
      setBusy(false)
    }
  }

  const create = () =>
    run(async () => {
      await ops.create({ type: newType, table_id: newTable || null, note: newNote.trim() || null })
      setCreating(false)
      setNewNote('')
    }, '已新建')

  const tableOptions = [{ id: '', code: '不指定桌' }, ...tables]

  const ticketCard = (t: Ticket) => (
    <View
      key={t.id}
      className={`card s08-card ${t.status === 'OPEN' ? 'card--bar' : t.status === 'IN_PROGRESS' ? 'card--bar-warn' : ''}`}
    >
      <View className='row'>
        <Text className='list__title'>
          {t.table_code ? `${t.table_code} · ` : ''}
          {TICKET_TEXT[t.type]}
        </Text>
        <Text className={`tag ${t.status === 'OPEN' && t.priority <= 1 ? 'tag--danger' : t.status === 'IN_PROGRESS' ? 'tag--warning' : t.status === 'OPEN' ? 'tag--brand' : ''}`}>
          {TICKET_STATUS[t.status]}
        </Text>
      </View>
      <View className='muted'>
        {clockText(t.created_at)} · {t.source === 'USER' ? '顾客呼叫' : t.source === 'EVENT' ? '系统生成' : '店员新建'}
        {t.assignee_name ? ` · 负责人 ${t.assignee_name}${t.mine ? '（我）' : ''}` : ''}
      </View>
      {t.copy_label && <View className='muted'>{t.copy_label}</View>}
      {t.note && <View className='muted'>备注：{t.note}</View>}
      {t.cancel_reason && t.status === 'CANCELLED' && <View className='muted'>取消原因：{t.cancel_reason}</View>}
      {teachFor === t.id && (
        <View>
          <Text className='muted'>教了哪款、几位客人（可跳过；教学不收费，只记工作量）</Text>
          <TitlePicker value={teachTitle} onChange={setTeachTitle} />
          <Picker mode='selector' range={PLAYER_OPTIONS} value={teachPlayers} onChange={(e) => setTeachPlayers(Number(e.detail.value))}>
            <View className='row'>
              <Text>人数</Text>
              <Text>{PLAYER_OPTIONS[teachPlayers]} ›</Text>
            </View>
          </Picker>
          <View className='row'>
            <Button
              size='mini'
              type='primary'
              disabled={busy || undefined}
              onClick={() => run(() => ops.complete(t.id, { title_id: teachTitle?.id ?? null, players: teachPlayers || null }), '已完成')}
            >
              完成
            </Button>
            <Button size='mini' onClick={() => setTeachFor(undefined)}>
              返回
            </Button>
          </View>
        </View>
      )}
      {(t.status === 'OPEN' || t.status === 'IN_PROGRESS') && reasonFor !== t.id && teachFor !== t.id && (
        <View className='row row--end'>
          {t.status === 'OPEN' && (
            <Button size='mini' type='primary' disabled={busy || undefined} onClick={() => (track.track('staff_action', { action: 'claim_ticket', type: t.type }), run(() => ops.claim(t.id), '已领取'))}>
              领取
            </Button>
          )}
          {t.status === 'IN_PROGRESS' && (t.mine || can('ops.ticket.assign')) && t.type !== 'RESHELVE' && (
            <Button
              size='mini'
              type='primary'
              disabled={busy || undefined}
              onClick={() => (TEACH_TYPES.includes(t.type) ? setTeachFor(t.id) : run(() => ops.complete(t.id), '已完成'))}
            >
              完成
            </Button>
          )}
          {t.type === 'RESHELVE' && (
            <Button size='mini' onClick={() => nav.to(ROUTES.staff.S05Games)}>
              去归位
            </Button>
          )}
          {t.status === 'IN_PROGRESS' && (t.mine || can('ops.ticket.assign')) && (
            <Button size='mini' disabled={busy || undefined} onClick={() => run(() => ops.release(t.id), '已放弃')}>
              放弃
            </Button>
          )}
          {can('ops.ticket.assign') && staff.length > 0 && (
            <Picker mode='selector' range={staff.map((s) => s.name)} onChange={(e) => run(() => ops.assign(t.id, staff[Number(e.detail.value)].id), '已指派')}>
              <Button size='mini'>指派</Button>
            </Picker>
          )}
          {t.type !== 'RESHELVE' && (t.status === 'OPEN' || t.mine || can('ops.ticket.assign')) && (
            <Button size='mini' onClick={() => (setReasonFor(t.id), setReason(''))}>
              取消
            </Button>
          )}
        </View>
      )}
      {reasonFor === t.id && (
        <View>
          <Input className='field' placeholder='取消原因（必填）' maxlength={200} value={reason} onInput={(e) => setReason(e.detail.value)} />
          <View className='row'>
            <Button size='mini' type='warn' disabled={busy || !reason.trim() || undefined} onClick={() => run(() => ops.cancel(t.id, reason.trim()), '已取消')}>
              确认取消
            </Button>
            <Button size='mini' onClick={() => setReasonFor(undefined)}>
              返回
            </Button>
          </View>
        </View>
      )}
    </View>
  )

  const caseCard = (c: ExceptionCase) => (
    <View key={c.id} className={`card s08-card ${c.status === 'OPEN' ? 'card--bar-danger s08-card--exc' : ''}`}>
      <View className='row'>
        <Text className='list__title'>
          {c.table_code ? `${c.table_code} · ` : ''}
          {EXCEPTION_TEXT[c.type]}
        </Text>
        <Text className={c.status === 'OPEN' ? 'tag tag--danger' : 'tag'}>
          {c.status === 'OPEN' ? '待处理' : c.status === 'RESOLVED' ? '已自动关闭' : '已手工关闭'}
        </Text>
      </View>
      <View className='muted'>
        {clockText(c.opened_at)} 打开
        {c.amount_fen != null ? ` · ${yuan(c.amount_fen)}` : ''}
        {c.closed_by_name ? ` · ${c.closed_by_name} 关闭` : ''}
      </View>
      {c.close_reason && <View className='muted'>原因：{c.close_reason}</View>}
      {c.ref_type === 'RENTAL' && (
        <Button size='mini' onClick={() => nav.to(`${ROUTES.staff.S15Rentals}?id=${c.ref_id}`)}>
          查看租借
        </Button>
      )}
      {c.status === 'OPEN' && reasonFor !== c.id && (
        <Button size='mini' onClick={() => (setReasonFor(c.id), setReason(''))}>
          手工关闭
        </Button>
      )}
      {reasonFor === c.id && (
        <View>
          <Input className='field' placeholder='关闭原因（必填）' maxlength={200} value={reason} onInput={(e) => setReason(e.detail.value)} />
          <View className='row'>
            <Button
              size='mini'
              type='warn'
              disabled={busy || !reason.trim() || undefined}
              onClick={() => run(() => ops.dismiss(c.id, reason.trim()), '已关闭')}
            >
              确认关闭
            </Button>
            <Button size='mini' onClick={() => setReasonFor(undefined)}>
              返回
            </Button>
          </View>
        </View>
      )}
    </View>
  )

  return (
    <View className='page s08'>
      <View className='seg seg--dark'>
        <Text className={`seg__item ${tab === 'tickets' ? 'seg__item--active' : ''}`} onClick={() => setTab('tickets')}>
          工单{view === 'open' && tickets.length ? ` ${tickets.length}` : ''}
        </Text>
        <Text className={`seg__item ${tab === 'exceptions' ? 'seg__item--active' : ''}`} onClick={() => setTab('exceptions')}>
          异常{excView === 'open' && cases.length ? ` ${cases.length}` : ''}
        </Text>
      </View>
      {tab === 'tickets' && (
        <>
          <View className='chips'>
            {(Object.keys(VIEW_TEXT) as View_[]).map((v) => (
              <Text key={v} className={`chip ${view === v ? 'chip--on' : ''}`} onClick={() => (setView(v), loadTickets(v))}>
                {VIEW_TEXT[v]}
              </Text>
            ))}
            {!creating && (
              <Text className='chip' onClick={() => setCreating(true)}>
                + 新建
              </Text>
            )}
          </View>
          {creating && (
            <View className='card'>
              <View className='chips'>
                {STAFF_TYPES.map((k) => (
                  <Text key={k} className={`chip ${newType === k ? 'chip--on' : ''}`} onClick={() => setNewType(k)}>
                    {TICKET_TEXT[k]}
                  </Text>
                ))}
              </View>
              <Picker
                mode='selector'
                range={tableOptions.map((t) => t.code)}
                value={Math.max(
                  0,
                  tableOptions.findIndex((t) => t.id === newTable)
                )}
                onChange={(e) => setNewTable(tableOptions[Number(e.detail.value)].id)}
              >
                <View className='row'>
                  <Text>桌位</Text>
                  <Text>{tableOptions.find((t) => t.id === newTable)?.code ?? '不指定桌'} ›</Text>
                </View>
              </Picker>
              <Input
                className='field'
                placeholder='备注（最多 100 字，不要写个人资料）'
                maxlength={100}
                value={newNote}
                onInput={(e) => setNewNote(e.detail.value)}
              />
              <View className='row'>
                <Button size='mini' type='primary' disabled={busy || undefined} onClick={create}>
                  新建工单
                </Button>
                <Button size='mini' onClick={() => setCreating(false)}>
                  取消
                </Button>
              </View>
            </View>
          )}
          {tickets.length === 0 && (
            <View className='card center muted'>
              <Text>{view === 'open' ? '没有待领取的工单' : view === 'mine' ? '你手上没有工单' : '今天还没有工单'}</Text>
            </View>
          )}
          {tickets.map(ticketCard)}
        </>
      )}
      {tab === 'exceptions' && (
        <>
          <View className='chips'>
            <Text className={`chip ${excView === 'open' ? 'chip--on' : ''}`} onClick={() => (setExcView('open'), loadCases('open'))}>
              待处理
            </Text>
            <Text className={`chip ${excView === 'recent' ? 'chip--on' : ''}`} onClick={() => (setExcView('recent'), loadCases('recent'))}>
              最近 7 天已关闭
            </Text>
          </View>
          {cases.length === 0 && (
            <View className='card center muted'>
              <Text>{excView === 'open' ? '没有待处理的异常' : '最近没有关闭的异常'}</Text>
            </View>
          )}
          {cases.map(caseCard)}
        </>
      )}
    </View>
  )
}
