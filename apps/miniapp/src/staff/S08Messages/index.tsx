import { dictTag } from '@/services/dicts'
import { dictLabel } from '@boardgame/labels'
import { Button, Input, Picker, Text, View } from '@tarojs/components'
import { useDidShow, useRouter } from '@tarojs/taro'
import { useCallback, useState } from 'react'
import { nav, toast, track } from '@/adapters'
import { fmtDateTime, N_, tt, useT } from '@/i18n'
import '@/components/GameBlocks/index.scss'
import { useSession } from '@/hooks/useSession'
import TitlePicker, { type PickedTitle } from '@/components/TitlePicker'
import { ROUTES } from '@/routes'
import { call, errorText } from '@/services/api'
import { yuan } from '@/services/money'
import { notices, useRealtime, type Notice } from '@/services/notices'
import { noticeTarget, noticeText } from '@/services/noticeText'
import { STAFF_TYPES, ops, type ExceptionCase, type Ticket, type TicketType } from '@/services/ops'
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
const VIEW_TEXT: Record<View_, string> = { open: N_('待领取'), mine: N_('我的'), all: N_('今天全部') }

/**
 * S-08 消息中心（S8a spec §8）：工单分页（待领取 / 我的 / 今天全部；新建；领取、放弃、完成、取消、店长指派），
 * 异常分页（打开中 / 最近关闭；关闭填原因）。打开即把站内通知标为已读；收到实时信号自动刷新。
 */
export default function S08Messages() {
  usePageView('S-08')
  const { t } = useT()
  const PLAYER_OPTIONS = [t('不填'), ...Array.from({ length: 12 }, (_, i) => t('{{count}} 人', { count: i + 1 }))]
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
  const [notes, setNotes] = useState<Notice[]>([])
  const [allNotes, setAllNotes] = useState(false)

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

  // 先取通知列表（read 字段记下哪些是新的），再标记已读，铃铛红点随之清零（S22）
  const loadNotes = useCallback(() => {
    notices
      .list()
      .then(setNotes)
      .catch(() => setNotes([]))
      .finally(() => notices.read().catch(() => undefined))
  }, [])
  const openNote = (n: Notice) => {
    const target = noticeTarget(n.template)
    if (target === 'handover') nav.to(ROUTES.staff.S12Handover)
    else if (target) setTab(target)
  }

  useDidShow(() => {
    loadTickets(view)
    loadCases(excView)
    loadNotes()
    ses
      .board()
      .then((b) => setTables(b.tables.map((tk) => ({ id: tk.table_id, code: tk.code }))))
      .catch(() => undefined)
    call<{ id: string; display_name: string; status: string }[]>('/api/v1/iam/staff')
      .then((rows) => setStaff(rows.filter((s) => s.status === 'ACTIVE').map((s) => ({ id: s.id, name: s.display_name }))))
      .catch(() => setStaff([]))
  })
  useRealtime(['tickets', 'exceptions', 'notifications'], () => {
    loadTickets(view)
    loadCases(excView)
    loadNotes()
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
    }, t('已新建'))

  const tableOptions = [{ id: '', code: t('不指定桌') }, ...tables]

  const ticketCard = (tk: Ticket) => (
    <View
      key={tk.id}
      className={`card s08-card ${tk.status === 'OPEN' ? 'card--bar' : tk.status === 'IN_PROGRESS' ? 'card--bar-warn' : ''}`}
    >
      <View className='row'>
        <Text className='list__title'>
          {tk.table_code ? `${tk.table_code} · ` : ''}
          {dictLabel('ops.ticket_type', tk.type)}
        </Text>
        <Text className={tk.status === 'OPEN' && tk.priority <= 1 ? 'tag tag--danger' : dictTag('ops.ticket_status', tk.status)}>
          {dictLabel('ops.ticket_status', tk.status)}
        </Text>
      </View>
      <View className='muted'>
        {clockText(tk.created_at)} · {tk.source === 'USER' ? t('顾客呼叫') : tk.source === 'EVENT' ? t('系统生成') : t('店员新建')}
        {tk.assignee_name ? ` · ${t('负责人 {{name}}', { name: tk.assignee_name })}${tk.mine ? t('（我）') : ''}` : ''}
      </View>
      {tk.copy_label && <View className='muted'>{tk.copy_label}</View>}
      {tk.note && <View className='muted'>{t('备注：{{note}}', { note: tk.note })}</View>}
      {tk.cancel_reason && tk.status === 'CANCELLED' && <View className='muted'>{t('取消原因：{{reason}}', { reason: tt(tk.cancel_reason) })}</View>}
      {teachFor === tk.id && (
        <View>
          <Text className='muted'>{t('教了哪款、几位客人（可跳过；教学不收费，只记工作量）')}</Text>
          <TitlePicker value={teachTitle} onChange={setTeachTitle} />
          <Picker mode='selector' range={PLAYER_OPTIONS} value={teachPlayers} onChange={(e) => setTeachPlayers(Number(e.detail.value))}>
            <View className='row'>
              <Text>{t('人数')}</Text>
              <Text>{PLAYER_OPTIONS[teachPlayers]} ›</Text>
            </View>
          </Picker>
          <View className='row'>
            <Button
              size='mini'
              type='primary'
              disabled={busy || undefined}
              onClick={() => run(() => ops.complete(tk.id, { title_id: teachTitle?.id ?? null, players: teachPlayers || null }), t('已完成'))}
            >
              {t('完成')}
            </Button>
            <Button size='mini' onClick={() => setTeachFor(undefined)}>
              {t('返回')}
            </Button>
          </View>
        </View>
      )}
      {(tk.status === 'OPEN' || tk.status === 'IN_PROGRESS') && reasonFor !== tk.id && teachFor !== tk.id && (
        <View className='row row--end'>
          {tk.status === 'OPEN' && (
            <Button size='mini' type='primary' disabled={busy || undefined} onClick={() => (track.track('staff_action', { action: 'claim_ticket', type: tk.type }), run(() => ops.claim(tk.id), t('已领取')))}>
              {t('领取')}
            </Button>
          )}
          {tk.status === 'IN_PROGRESS' && (tk.mine || can('ops.ticket.assign')) && tk.type !== 'RESHELVE' && (
            <Button
              size='mini'
              type='primary'
              disabled={busy || undefined}
              onClick={() => (TEACH_TYPES.includes(tk.type) ? setTeachFor(tk.id) : run(() => ops.complete(tk.id), t('已完成')))}
            >
              {t('完成')}
            </Button>
          )}
          {tk.type === 'RESHELVE' && (
            <Button size='mini' onClick={() => nav.to(ROUTES.staff.S05Games)}>
              {t('去归位')}
            </Button>
          )}
          {tk.status === 'IN_PROGRESS' && (tk.mine || can('ops.ticket.assign')) && (
            <Button size='mini' disabled={busy || undefined} onClick={() => run(() => ops.release(tk.id), t('已放弃'))}>
              {t('放弃')}
            </Button>
          )}
          {can('ops.ticket.assign') && staff.length > 0 && (
            <Picker mode='selector' range={staff.map((s) => s.name)} onChange={(e) => run(() => ops.assign(tk.id, staff[Number(e.detail.value)].id), t('已指派'))}>
              <Button size='mini'>{t('指派')}</Button>
            </Picker>
          )}
          {tk.type !== 'RESHELVE' && (tk.status === 'OPEN' || tk.mine || can('ops.ticket.assign')) && (
            <Button size='mini' onClick={() => (setReasonFor(tk.id), setReason(''))}>
              {t('取消')}
            </Button>
          )}
        </View>
      )}
      {reasonFor === tk.id && (
        <View>
          <Input className='field' placeholder={t('取消原因（必填）')} maxlength={200} value={reason} onInput={(e) => setReason(e.detail.value)} />
          <View className='row'>
            <Button size='mini' type='warn' disabled={busy || !reason.trim() || undefined} onClick={() => run(() => ops.cancel(tk.id, reason.trim()), t('已取消'))}>
              {t('确认取消')}
            </Button>
            <Button size='mini' onClick={() => setReasonFor(undefined)}>
              {t('返回')}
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
          {dictLabel('ops.exception_type', c.type)}
        </Text>
        <Text className={c.status === 'OPEN' ? 'tag tag--danger' : 'tag'}>
          {c.status === 'OPEN' ? t('待处理') : c.status === 'RESOLVED' ? t('已自动关闭') : t('已手工关闭')}
        </Text>
      </View>
      <View className='muted'>
        {t('{{time}} 打开', { time: clockText(c.opened_at) })}
        {c.amount_fen != null ? ` · ${yuan(c.amount_fen)}` : ''}
        {c.closed_by_name ? ` · ${t('{{name}} 关闭', { name: c.closed_by_name })}` : ''}
      </View>
      {c.close_reason && <View className='muted'>{t('原因：{{reason}}', { reason: c.close_reason })}</View>}
      {c.ref_type === 'RENTAL' && (
        <Button size='mini' onClick={() => nav.to(`${ROUTES.staff.S15Rentals}?id=${c.ref_id}`)}>
          {t('查看租借')}
        </Button>
      )}
      {c.status === 'OPEN' && reasonFor !== c.id && (
        <Button size='mini' onClick={() => (setReasonFor(c.id), setReason(''))}>
          {t('手工关闭')}
        </Button>
      )}
      {reasonFor === c.id && (
        <View>
          <Input className='field' placeholder={t('关闭原因（必填）')} maxlength={200} value={reason} onInput={(e) => setReason(e.detail.value)} />
          <View className='row'>
            <Button
              size='mini'
              type='warn'
              disabled={busy || !reason.trim() || undefined}
              onClick={() => run(() => ops.dismiss(c.id, reason.trim()), t('已关闭'))}
            >
              {t('确认关闭')}
            </Button>
            <Button size='mini' onClick={() => setReasonFor(undefined)}>
              {t('返回')}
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
          {t('工单')}
          {view === 'open' && tickets.length ? ` ${tickets.length}` : ''}
        </Text>
        <Text className={`seg__item ${tab === 'exceptions' ? 'seg__item--active' : ''}`} onClick={() => setTab('exceptions')}>
          {t('异常')}
          {excView === 'open' && cases.length ? ` ${cases.length}` : ''}
        </Text>
      </View>
      {tab === 'tickets' && (
        <>
          {notes.length > 0 && (
            <View className='card s08-notes'>
              <Text className='card__title'>{t('通知')}</Text>
              {(allNotes ? notes : notes.slice(0, 5)).map((n) => (
                <View key={n.id} className={`s08-note${n.read ? '' : ' s08-note--new'}`} onClick={() => openNote(n)}>
                  <Text className='s08-note__text'>{noticeText(n)}</Text>
                  <Text className='muted'>{fmtDateTime(n.created_at)}</Text>
                </View>
              ))}
              {notes.length > 5 && (
                <Text className='muted s08-notes__more' onClick={() => setAllNotes(!allNotes)}>
                  {allNotes ? t('收起') : t('查看全部 {{n}} 条', { n: notes.length })}
                </Text>
              )}
            </View>
          )}
          <View className='chips'>
            {(Object.keys(VIEW_TEXT) as View_[]).map((v) => (
              <Text key={v} className={`chip ${view === v ? 'chip--on' : ''}`} onClick={() => (setView(v), loadTickets(v))}>
                {t(VIEW_TEXT[v])}
              </Text>
            ))}
            {!creating && (
              <Text className='chip' onClick={() => setCreating(true)}>
                {t('+ 新建')}
              </Text>
            )}
          </View>
          {creating && (
            <View className='card'>
              <View className='chips'>
                {STAFF_TYPES.map((k) => (
                  <Text key={k} className={`chip ${newType === k ? 'chip--on' : ''}`} onClick={() => setNewType(k)}>
                    {dictLabel('ops.ticket_type', k)}
                  </Text>
                ))}
              </View>
              <Picker
                mode='selector'
                range={tableOptions.map((tk) => tk.code)}
                value={Math.max(
                  0,
                  tableOptions.findIndex((tk) => tk.id === newTable)
                )}
                onChange={(e) => setNewTable(tableOptions[Number(e.detail.value)].id)}
              >
                <View className='row'>
                  <Text>{t('桌位')}</Text>
                  <Text>{tableOptions.find((tk) => tk.id === newTable)?.code ?? t('不指定桌')} ›</Text>
                </View>
              </Picker>
              <Input
                className='field'
                placeholder={t('备注（最多 100 字，不要写个人资料）')}
                maxlength={100}
                value={newNote}
                onInput={(e) => setNewNote(e.detail.value)}
              />
              <View className='row'>
                <Button size='mini' type='primary' disabled={busy || undefined} onClick={create}>
                  {t('新建工单')}
                </Button>
                <Button size='mini' onClick={() => setCreating(false)}>
                  {t('取消')}
                </Button>
              </View>
            </View>
          )}
          {tickets.length === 0 && (
            <View className='card center muted'>
              <Text>{view === 'open' ? t('没有待领取的工单') : view === 'mine' ? t('你手上没有工单') : t('今天还没有工单')}</Text>
            </View>
          )}
          {tickets.map(ticketCard)}
        </>
      )}
      {tab === 'exceptions' && (
        <>
          <View className='chips'>
            <Text className={`chip ${excView === 'open' ? 'chip--on' : ''}`} onClick={() => (setExcView('open'), loadCases('open'))}>
              {t('待处理')}
            </Text>
            <Text className={`chip ${excView === 'recent' ? 'chip--on' : ''}`} onClick={() => (setExcView('recent'), loadCases('recent'))}>
              {t('最近 7 天已关闭')}
            </Text>
          </View>
          {cases.length === 0 && (
            <View className='card center muted'>
              <Text>{excView === 'open' ? t('没有待处理的异常') : t('最近没有关闭的异常')}</Text>
            </View>
          )}
          {cases.map(caseCard)}
        </>
      )}
    </View>
  )
}
