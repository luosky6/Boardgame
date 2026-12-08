import { Input, ScrollView, Text, View } from '@tarojs/components'
import { useDidHide, useDidShow } from '@tarojs/taro'
import { useCallback, useEffect, useRef, useState } from 'react'
import { confirm, layout, nav, storage, toast, track } from '@/adapters'
import BoardTableCard from '@/components/BoardTable'
import Elapsed from '@/components/Elapsed'
import Icon from '@/components/Icon'
import type { IconName } from '@/components/Icon/paths'
import SeatOps, { type OpSeat } from '@/components/SeatOps'
import Sheet from '@/components/Sheet'
import TabBar from '@/components/TabBar'
import { useSession } from '@/hooks/useSession'
import { useRealtime } from '@/services/notices'
import { ROUTES, STAFF_TABS } from '@/routes'
import { call, errorText } from '@/services/api'
import { moveText, toggle, type PickedSeat } from '@/services/board'
import { currentFloor, type MapElement } from '@/services/floorMap'
import { gam, placement, type Floor } from '@/services/games'
import { rsv } from '@/services/rsv'
import { seatName, ses, type Board, type BoardSeat, type BoardTable } from '@/services/ses'
import { boardStats, parseBoardView, pickedText, staffMapLayout, type BoardView } from '@/services/staffMap'
import { clockOffset, clockText, elapsed, hitTest } from '@/services/timer'
import { usePageView } from '@/hooks/usePageView'
import MessageBell from '@/components/MessageBell'
import './index.scss'

const POLL_MS = 30000
const CARD_PREFIX = 'tb-'
const VIEW_KEY = 's01.view'
const FLOOR_KEY = 's01.floor'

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
 * S14d：平面图（按门店地图摆桌，可切楼层）/ 列表两种视图；四格统计；多选深色浮条；点有人的桌弹出桌位卡。
 */
export default function S01Tables() {
  usePageView('S-01')
  const { can } = useSession({ staff: true })
  const [board, setBoard] = useState<Board>()
  const [offset, setOffset] = useState(0)
  const [selected, setSelected] = useState<PickedSeat[]>([])
  const [picking, setPicking] = useState(false)
  const [drag, setDrag] = useState<Drag>()
  const [editing, setEditing] = useState<string>()
  const [reason, setReason] = useState('')
  const [busy, setBusy] = useState(false)
  const timer = useRef<ReturnType<typeof setInterval>>()
  const [view, setViewState] = useState<BoardView>(() => parseBoardView(storage.get(VIEW_KEY)))
  const [floorPick, setFloorPick] = useState<string | undefined>(() => (storage.get(FLOOR_KEY) as string) || undefined)
  const [map, setMap] = useState<Floor>()
  const [waiting, setWaiting] = useState<number>()
  const [reshelve, setReshelve] = useState<number>()
  const [sheet, setSheet] = useState<string>()
  const [more, setMore] = useState(false)
  const setView = (v: BoardView) => (setViewState(v), storage.set(VIEW_KEY, v))
  const setFloor = (f: string) => (setFloorPick(f), storage.set(FLOOR_KEY, f))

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
    // 地图和两个计数只是辅助信息，失败不提示
    gam.floor().then(setMap, () => undefined)
    rsv.arrivals().then((a) => setWaiting(a.reservations.length + a.parties.length), () => setWaiting(undefined))
    placement.toReshelveCount().then((r) => setReshelve(r.count), () => setReshelve(undefined))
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
      setMore(false)
      await load()
    } catch (e) {
      toast(errorText(e))
    }
  }

  const tapTable = (t: BoardTable) => {
    if (picking) return doMove(selected, t.table_id)
    if (t.session_id) return setSheet(t.table_id)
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

  const stats = boardStats(tables)
  const floors = map?.floors ?? []
  const floor = currentFloor(floors, floorPick)
  const layoutMap = map ? staffMapLayout(map.elements as unknown as MapElement[], floor, tables.map((t) => t.table_id)) : undefined
  const unplaced = layoutMap ? tables.filter((t) => layoutMap.unplaced.includes(t.table_id)) : tables
  const showMap = view === 'map' && !!layoutMap && layoutMap.tables.length + layoutMap.unplaced.length > 0
  const sheetTable = sheet ? tableOf(sheet) : undefined
  const canPlus = (t: BoardTable) => t.service_status !== 'MAINTENANCE' && can('ses.seat.add') && (!!t.session_id || can('ses.table.lock'))

  const card = (t: BoardTable, box?: { x: number; y: number; w: number; h: number; round: boolean }) => (
    <BoardTableCard
      key={t.table_id}
      table={t}
      offset={offset}
      selectedIds={selected.map((x) => x.id)}
      box={box}
      focus={sheet === t.table_id}
      canPlus={canPlus(t)}
      onTap={() => tapTable(t)}
      onSeat={(s) => tapSeat(t, s)}
      onSeatLong={(s, e) => startDrag(t, s, e as never)}
      onPlus={() => plusOne(t)}
    >
      {!box && can('str.table.maintain') && !t.session_id && editing !== t.table_id && (
        <Text className='board-table__link' onClick={(e) => (e.stopPropagation(), setEditing(t.table_id), setReason(''))}>
          {t.service_status === 'MAINTENANCE' ? '恢复' : '停用'}
        </Text>
      )}
      {!box && editing === t.table_id && (
        <View onClick={(e) => e.stopPropagation()}>
          <Input
            className='field'
            placeholder={t.service_status === 'MAINTENANCE' ? '恢复说明（必填）' : '停用原因（必填）'}
            maxlength={200}
            value={reason}
            onInput={(e) => setReason(e.detail.value)}
          />
          <View className='row'>
            <Text className={`btn btn--primary btn--small ${busy ? 'btn--disabled' : ''}`} onClick={() => !busy && toggleService(t)}>
              确认
            </Text>
            <Text className='btn btn--ghost btn--small' onClick={() => setEditing(undefined)}>
              取消
            </Text>
          </View>
        </View>
      )}
    </BoardTableCard>
  )

  const quick = (text: string, icon: IconName, go: () => void, primary = false) => (
    <View className={`s01-quick ${primary ? 's01-quick--primary' : ''}`} onClick={go}>
      <Icon name={icon} size={40} />
      <Text>{text}</Text>
    </View>
  )

  return (
    <View className='page s01' onTouchMove={(e) => moveDrag(e as never)} onTouchEnd={endDrag}>
      <MessageBell />
      <View className='s01__head'>
        <Text className='page__title s01__title'>桌况</Text>
        {floors.length > 1 && view === 'map' && (
          <View className='seg s01__floors'>
            {floors.map((f) => (
              <Text key={f.code} className={`seg__item ${f.code === floor ? 'seg__item--active' : ''}`} onClick={() => setFloor(f.code)}>
                {f.code}
              </Text>
            ))}
          </View>
        )}
        <View className='s01__views'>
          <View className={`s01__view ${view === 'map' ? 's01__view--on' : ''}`} onClick={() => setView('map')}>
            <Icon name='map' size={32} />
          </View>
          <View className={`s01__view ${view === 'list' ? 's01__view--on' : ''}`} onClick={() => setView('list')}>
            <Icon name='list' size={32} />
          </View>
        </View>
      </View>
      <View className='s01__stats'>
        <View className='s01__stat'>
          <Text className='muted'>在店</Text>
          <Text className='s01__stat-value'>{stats.people} 人</Text>
        </View>
        <View className='s01__stat'>
          <Text className='muted'>空桌</Text>
          <Text className='s01__stat-value'>
            {stats.free} / {stats.total}
          </Text>
        </View>
        <View className='s01__stat' onClick={() => nav.to(ROUTES.staff.S10Reservations)}>
          <Text className='muted'>待到店</Text>
          <Text className='s01__stat-value'>{waiting ?? '—'} 组</Text>
        </View>
        <View className='s01__stat' onClick={() => nav.to(ROUTES.staff.S05Games)}>
          <Text className='muted'>待归位</Text>
          <Text className={`s01__stat-value ${reshelve ? 's01__stat-value--warn' : ''}`}>{reshelve ?? '—'} 盒</Text>
        </View>
      </View>
      {picking && (
        <View className='card board-hint'>
          <Text>请点目标桌（{selected.length} 位）</Text>
          <Text className='btn btn--ghost btn--small' onClick={() => setPicking(false)}>
            取消
          </Text>
        </View>
      )}
      {showMap && layoutMap && layoutMap.tables.length > 0 && (
        <ScrollView scrollX className='s01-map__scroll'>
          <View className='s01-map' style={{ width: layout.px(layoutMap.width), height: layout.px(layoutMap.height) }}>
            {layoutMap.fixtures.map((f) => (
              <View
                key={f.id}
                className={`s01-fix s01-fix--${f.kind}`}
                style={{ left: layout.px(f.x), top: layout.px(f.y), width: layout.px(f.w), height: layout.px(f.h) }}
              >
                {f.label && <Text className='s01-fix__label'>{f.label}</Text>}
              </View>
            ))}
            {layoutMap.tables.map((b) => {
              const t = tableOf(b.ref_id ?? '')
              return t ? card(t, b) : null
            })}
          </View>
        </ScrollView>
      )}
      {showMap && (
        <View className='s01-legend'>
          {[
            ['free', '空闲'],
            ['busy', '使用中'],
            ['held', '预定'],
            ['alert', '超员 / 结账中'],
            ['off', '停用']
          ].map(([k, text]) => (
            <View key={k} className='s01-legend__item'>
              <Text className={`s01-legend__dot s01-legend__dot--${k}`} />
              <Text>{text}</Text>
            </View>
          ))}
          {/* 定稿外：席位按同桌入座先后分深浅，图例沿用图例行的样式 */}
          <View className='s01-legend__item'>
            <View className='s01-legend__shades'>
              <Text className='s01-legend__shade s01-legend__shade--1' />
              <Text className='s01-legend__shade s01-legend__shade--2' />
              <Text className='s01-legend__shade s01-legend__shade--3' />
            </View>
            <Text>同桌越早入座越深</Text>
          </View>
        </View>
      )}
      {showMap && unplaced.length > 0 && <Text className='card__title'>没摆进地图的桌</Text>}
      <View className='board'>{(showMap ? unplaced : tables).map((t) => card(t))}</View>

      {selected.length > 0 && !picking && (
        <View className='s01-pick'>
          {more && (
            <View className='s01-pick__ops'>
              <SeatOps seats={opSeats} can={can} offset={offset} onDone={() => (setSelected([]), setMore(false), load())} />
            </View>
          )}
          <View className='s01-pick__bar'>
            <Text className='s01-pick__text'>{pickedText(selected, (id) => tableOf(id)?.short_code ?? '')}</Text>
            {can('ses.seats.move') && (
              <Text className='s01-pick__btn' onClick={() => setPicking(true)}>
                移到…
              </Text>
            )}
            <Text className='s01-pick__btn s01-pick__btn--primary' onClick={() => setMore(!more)}>
              {more ? '收起' : '操作'}
            </Text>
            <Text className='s01-pick__close' onClick={() => (setSelected([]), setMore(false))}>
              ×
            </Text>
          </View>
        </View>
      )}
      {drag && (
        <View className='drag-ghost' style={{ left: `${drag.x}px`, top: `${drag.y}px` }}>
          <Text>{drag.seats.map((s) => s.name).join('、')}</Text>
        </View>
      )}

      <Sheet open={!!sheetTable} onClose={() => setSheet(undefined)}>
        {sheetTable && (
          <View className='s01-sheet'>
            <View className='row'>
              <View>
                <Text className='s01-sheet__title'>
                  {sheetTable.short_code}
                  {sheetTable.name ? ` · ${sheetTable.name}` : ''}
                </Text>
                <View className='muted'>
                  {sheetTable.locked_at ? `锁桌 ${clockText(sheetTable.locked_at)} · ` : ''}
                  {sheetTable.seats.length} 人（会员 {sheetTable.seats.filter((x) => x.bound).length}，访客{' '}
                  {sheetTable.seats.filter((x) => !x.bound).length}）
                </View>
              </View>
              <Text className={`tag ${sheetTable.over_capacity ? 'tag--danger' : 'tag--brand'}`}>
                {sheetTable.seats.length} / {sheetTable.capacity}
              </Text>
            </View>
            <View className='s01-sheet__seats'>
              {sheetTable.seats.map((x) => (
                <View key={x.id} className='s01-sheet__seat' onClick={() => (setSheet(undefined), tapSeat(sheetTable, x))}>
                  <Text className={`seat ${x.bound ? 'seat--bound seat--shade-1' : 'seat--shade-0'}`}>{seatName(x)}</Text>
                  <Elapsed className='muted' startedAt={x.started_at} offset={offset} />
                </View>
              ))}
            </View>
            <View className='s01-sheet__grid'>
              {canPlus(sheetTable) && quick('加人', 'plus', () => (setSheet(undefined), plusOne(sheetTable)))}
              {quick('登记桌游', 'box', () => nav.to(`${ROUTES.staff.S05Games}?pick=${sheetTable.table_id}&code=${sheetTable.code}`))}
              {quick('点单', 'cup', () => {
                // 定稿 S-01 点桌：一位玩家直接代点；多位进会话详情选人
                const only = sheetTable.seats.length === 1 ? sheetTable.seats[0] : undefined
                nav.to(only ? `${ROUTES.staff.S10Order}?seat=${only.id}&label=${encodeURIComponent(seatName(only))}` : `${ROUTES.staff.S03Session}?id=${sheetTable.session_id}`)
              })}
              {quick('换 / 合 / 拆', 'refresh', () => nav.to(`${ROUTES.staff.S03Session}?id=${sheetTable.session_id}`))}
              {quick('改开始时间', 'clock', () => nav.to(`${ROUTES.staff.S03Session}?id=${sheetTable.session_id}`))}
              {quick('呼叫记录', 'bell', () => nav.to(ROUTES.staff.S08Messages))}
              {quick('详情', 'list', () => nav.to(`${ROUTES.staff.S03Session}?id=${sheetTable.session_id}`))}
              {can('ses.checkout.assist') &&
                quick(
                  '整桌结账',
                  'coin',
                  () => {
                    setSheet(undefined)
                    setSelected(sheetTable.seats.map((x) => pick(sheetTable, x)))
                    setMore(true)
                  },
                  true
                )}
            </View>
          </View>
        )}
      </Sheet>
      <TabBar tabs={STAFF_TABS} current={ROUTES.staff.S01Tables} />
    </View>
  )
}
