import { Button, Input, Text, View } from '@tarojs/components'
import { useDidHide, useDidShow } from '@tarojs/taro'
import { useCallback, useEffect, useRef, useState } from 'react'
import { confirm, layout, nav, toast, track } from '@/adapters'
import Elapsed from '@/components/Elapsed'
import SeatOps, { type OpSeat } from '@/components/SeatOps'
import TabBar from '@/components/TabBar'
import { useSession } from '@/hooks/useSession'
import { useRealtime } from '@/services/notices'
import { ROUTES, STAFF_TABS } from '@/routes'
import { call, errorText } from '@/services/api'
import { moveText, toggle, type PickedSeat } from '@/services/board'
import { scanAndOpen } from '@/services/scanOpen'
import { isNewSeat, seatName, ses, type Board, type BoardSeat, type BoardTable } from '@/services/ses'
import { clockOffset, clockText, elapsed, hitTest, shadeLevels } from '@/services/timer'
import { usePageView } from '@/hooks/usePageView'
import './index.scss'

const POLL_MS = 30000
const CARD_PREFIX = 'tb-'

interface Drag {
  seats: PickedSeat[]
  x: number
  y: number
}

/**
 * S-01 可视化桌况（S4 spec §4.1）：桌卡网格，玩家标记（昵称或访客编号 + 备注，越早越深，"新"标记）。
 * 点选玩家后可批量操作；长按玩家拖到另一张桌卡换桌，或选中后点"换桌"再点目标桌。
 * S8a：桌况变化通过实时信号即时刷新，另每 30 秒兜底刷新；计时只显示时长，费用由后端结账时计算。
 * S7a：空闲桌在预留窗口内显示"已预定 HH:MM · N 人"。
 */
export default function S01Tables() {
  usePageView('S-01')
  const { session, can } = useSession({ staff: true })
  const [board, setBoard] = useState<Board>()
  const [offset, setOffset] = useState(0)
  const [selected, setSelected] = useState<PickedSeat[]>([])
  const [picking, setPicking] = useState(false)
  const [drag, setDrag] = useState<Drag>()
  const [editing, setEditing] = useState<string>()
  const [reason, setReason] = useState('')
  const [busy, setBusy] = useState(false)
  const timer = useRef<ReturnType<typeof setInterval>>()

  const load = useCallback(async () => {
    try {
      const b = await ses.board()
      setOffset(clockOffset(b.server_time))
      setBoard(b)
      const alive = new Set(b.tables.flatMap((t) => t.seats.map((s) => s.id)))
      setSelected((sel) => sel.filter((s) => alive.has(s.id)))
    } catch (e) {
      toast(errorText(e))
    }
  }, [])

  const stop = () => {
    if (timer.current) clearInterval(timer.current)
    timer.current = undefined
  }
  useDidShow(() => {
    load()
    stop()
    timer.current = setInterval(load, POLL_MS)
  })
  useDidHide(stop)
  useRealtime(['board'], load)
  useEffect(() => stop, [])

  const tables = board?.tables ?? []
  const tableOf = (id: string) => tables.find((t) => t.table_id === id)

  const pick = (t: BoardTable, s: BoardSeat): PickedSeat => ({ id: s.id, tableId: t.table_id, name: seatName(s) })

  const doMove = async (seats: PickedSeat[], targetId: string) => {
    const target = tableOf(targetId)
    if (!target) return
    const moving = seats.filter((s) => s.tableId !== targetId)
    const emptied = tables.filter((t) => t.seats.length && t.seats.every((s) => moving.some((m) => m.id === s.id))).map((t) => t.code)
    const text = moveText(
      seats,
      targetId,
      { code: target.code, free: !target.session_id, activeCount: target.seats.length, capacity: target.capacity },
      emptied
    )
    if (!text) return toast('已在这张桌')
    if (target.service_status === 'MAINTENANCE') return toast('该桌停用中')
    if (!(await confirm('换桌', text))) return
    try {
      const out = await ses.move(
        moving.map((s) => s.id),
        targetId
      )
      toast(out.released_session_ids.length ? '已换桌，原桌已释放' : '已换桌')
      setSelected([])
      setPicking(false)
      await load()
    } catch (e) {
      toast(errorText(e))
    }
  }

  const tapTable = (t: BoardTable) => {
    if (picking) return doMove(selected, t.table_id)
    if (t.session_id) return nav.to(`${ROUTES.staff.S03Session}?id=${t.session_id}`)
    if (t.service_status === 'MAINTENANCE') return toast('该桌停用中')
    nav.to(`${ROUTES.staff.S02Register}?table_id=${t.table_id}&code=${t.code}&capacity=${t.capacity}`)
  }

  const plusOne = async (t: BoardTable) => {
    if (t.held && !t.session_id && !(await confirm('已预定', `此桌 ${clockText(t.held.start_at)} 已预定（${t.held.party_size} 人），确定继续登记？`))) return
    try {
      track.track('staff_action', { action: 'quick_add' })
      const out = await ses.register(t.table_id, 1, [], { confirmHeld: !!t.held })
      toast(out.over_capacity ? `已登记 1 位，超过建议人数 ${out.capacity}` : '已登记 1 位')
      await load()
    } catch (e) {
      toast(errorText(e))
    }
  }

  const tapSeat = (t: BoardTable, s: BoardSeat) => {
    if (picking) return doMove(selected, t.table_id)
    setSelected((sel) => toggle(sel, pick(t, s)))
  }

  const startDrag = (t: BoardTable, s: BoardSeat, e: { touches?: Array<{ clientX: number; clientY: number }> }) => {
    const touch = e.touches?.[0]
    const me = pick(t, s)
    const seats = selected.some((x) => x.id === s.id) ? selected : [me]
    toast(`${seatName(s)} 开始 ${clockText(s.started_at)} · 已 ${elapsed(s.started_at, Date.now() + offset)}`)
    setDrag({ seats, x: touch?.clientX ?? 0, y: touch?.clientY ?? 0 })
  }

  const moveDrag = (e: { touches?: Array<{ clientX: number; clientY: number }> }) => {
    const touch = e.touches?.[0]
    if (drag && touch) setDrag({ ...drag, x: touch.clientX, y: touch.clientY })
  }

  const endDrag = async () => {
    if (!drag) return
    const current = drag
    setDrag(undefined)
    const rects = await layout.measure('.board-table')
    const hit = hitTest(
      rects.map((r) => ({ ...r, id: r.id.slice(CARD_PREFIX.length) })),
      current.x,
      current.y
    )
    if (hit && current.seats.some((s) => s.tableId !== hit)) await doMove(current.seats, hit)
  }

  const toggleService = async (t: BoardTable) => {
    if (!reason.trim()) return toast('请填写原因')
    setBusy(true)
    try {
      const next = t.service_status === 'IN_SERVICE' ? 'MAINTENANCE' : 'IN_SERVICE'
      await call(`/api/v1/str/tables/${t.table_id}/service`, {
        method: 'POST',
        body: { service_status: next, reason: reason.trim(), version: t.version }
      })
      toast(next === 'MAINTENANCE' ? '已停用' : '已恢复')
      setEditing(undefined)
      setReason('')
      await load()
    } catch (e) {
      toast(errorText(e))
    } finally {
      setBusy(false)
    }
  }

  const opSeats: OpSeat[] = selected.flatMap((p) => {
    const t = tableOf(p.tableId)
    const s = t?.seats.find((x) => x.id === p.id)
    return t?.session_id && s
      ? [
          {
            id: s.id,
            label: s.label,
            nickname: s.nickname,
            bound: s.bound,
            sessionId: t.session_id,
            startedAt: s.started_at,
            status: s.status,
            checkoutId: s.checkout_id
          }
        ]
      : []
  })

  return (
    <View className='page' onTouchMove={(e) => moveDrag(e as never)} onTouchEnd={endDrag}>
      <View className='row'>
        <Text className='page__title'>桌况</Text>
        <Button size='mini' onClick={() => scanAndOpen(true)}>
          扫一扫
        </Button>
      </View>
      {session?.staff && (
        <Text className='muted'>
          {session.staff.display_name} · {session.staff.role_name}
        </Text>
      )}
      {picking && (
        <View className='card board-hint'>
          <Text>请点目标桌（{selected.length} 位）</Text>
          <Button size='mini' onClick={() => setPicking(false)}>
            取消
          </Button>
        </View>
      )}
      <View className='board'>
        {tables.map((t) => {
          const shades = shadeLevels(t.seats.map((s) => s.started_at))
          const maintenance = t.service_status === 'MAINTENANCE'
          return (
            <View
              key={t.table_id}
              id={`${CARD_PREFIX}${t.table_id}`}
              className={`board-table ${t.session_id ? 'board-table--busy' : ''} ${maintenance ? 'board-table--off' : ''}`}
              onClick={() => tapTable(t)}
            >
              <View className='row'>
                <Text className='board-table__code'>{t.short_code}</Text>
                <Text className={t.over_capacity ? 'error' : 'muted'}>
                  {t.seats.length}/{t.capacity}
                </Text>
              </View>
              {maintenance && <Text className='error'>停用中</Text>}
              {!maintenance && !t.session_id && !t.held && <Text className='muted'>空闲</Text>}
              {!maintenance && !t.session_id && t.held && (
                <Text className='error'>
                  已预定 {clockText(t.held.start_at)} · {t.held.party_size} 人
                </Text>
              )}
              {t.locked_at && <Elapsed className='muted' startedAt={t.locked_at} offset={offset} />}
              <View className='board-seats'>
                {t.seats.map((s, i) => {
                  const chosen = selected.some((x) => x.id === s.id)
                  return (
                    <View
                      key={s.id}
                      className={`seat seat--shade-${shades[i]} ${chosen ? 'seat--chosen' : ''} ${s.bound ? 'seat--bound' : ''} ${s.status === 'QUOTED' ? 'seat--quoted' : ''}`}
                      onClick={(e) => (e.stopPropagation(), tapSeat(t, s))}
                      onLongPress={(e) => startDrag(t, s, e as never)}
                    >
                      <Text>{seatName(s)}</Text>
                      {s.status === 'QUOTED' && <Text className='seat__note'>结账中</Text>}
                      {s.note && <Text className='seat__note'>{s.note}</Text>}
                      {t.session_id && isNewSeat(t.session_id, s) && <Text className='seat__new'>新</Text>}
                    </View>
                  )
                })}
              </View>
              {!maintenance && can('ses.seat.add') && (t.session_id || can('ses.table.lock')) && (
                <Button size='mini' className='board-table__plus' onClick={(e) => (e.stopPropagation(), plusOne(t))}>
                  +1
                </Button>
              )}
              {can('str.table.maintain') && !t.session_id && editing !== t.table_id && (
                <Text className='muted board-table__link' onClick={(e) => (e.stopPropagation(), setEditing(t.table_id), setReason(''))}>
                  {maintenance ? '恢复' : '停用'}
                </Text>
              )}
              {editing === t.table_id && (
                <View onClick={(e) => e.stopPropagation()}>
                  <Input
                    className='field'
                    placeholder={maintenance ? '恢复说明（必填）' : '停用原因（必填）'}
                    maxlength={200}
                    value={reason}
                    onInput={(e) => setReason(e.detail.value)}
                  />
                  <View className='row'>
                    <Button size='mini' type='primary' loading={busy || undefined} disabled={busy || undefined} onClick={() => toggleService(t)}>
                      确认
                    </Button>
                    <Button size='mini' onClick={() => setEditing(undefined)}>
                      取消
                    </Button>
                  </View>
                </View>
              )}
            </View>
          )
        })}
      </View>
      {selected.length > 0 && !picking && (
        <View className='board-actions'>
          {can('ses.seats.move') && (
            <Button size='mini' type='primary' onClick={() => setPicking(true)}>
              换桌（选中后点目标桌）
            </Button>
          )}
          <Button size='mini' onClick={() => setSelected([])}>
            取消选择
          </Button>
          <SeatOps seats={opSeats} can={can} offset={offset} onDone={() => (setSelected([]), load())} />
        </View>
      )}
      {drag && (
        <View className='drag-ghost' style={{ left: `${drag.x}px`, top: `${drag.y}px` }}>
          <Text>{drag.seats.map((s) => s.name).join('、')}</Text>
        </View>
      )}
      <Button size='mini' onClick={() => nav.to(ROUTES.staff.S08Messages)}>
        消息中心
      </Button>
      <TabBar tabs={STAFF_TABS} current={ROUTES.staff.S01Tables} />
    </View>
  )
}
