import { dictLabel } from '@boardgame/labels'
import { Input, ScrollView, Text, View } from '@tarojs/components'
import { useDidHide, useDidShow } from '@tarojs/taro'
import { useCallback, useEffect, useRef, useState } from 'react'
import { confirm, layout, nav, storage, toast, track } from '@/adapters'
import { useT } from '@/i18n'
import BoardTableCard from '@/components/BoardTable'
import Elapsed from '@/components/Elapsed'
import Icon from '@/components/Icon'
import type { IconName } from '@/components/Icon/paths'
import SeatMenu from '@/components/SeatMenu'
import type { OpSeat } from '@/components/SeatOps'
import Sheet from '@/components/Sheet'
import TabBar from '@/components/TabBar'
import { useSession } from '@/hooks/useSession'
import { useRealtime } from '@/services/notices'
import { ROUTES, STAFF_TABS } from '@/routes'
import { call, errorText } from '@/services/api'
import { moveText, toggle, type PickedSeat } from '@/services/board'
import { currentFloor, type MapElement } from '@/services/floorMap'
import { gam, placement, type Floor } from '@/services/games'
import { pendingOf, registerOp, staffPending } from '@/services/pending'
import { rsv } from '@/services/rsv'
import { cachedUserId } from '@/services/session'
import { seatName, ses, type Board, type BoardSeat, type BoardTable, type RegisterBody, type Session } from '@/services/ses'
import { bindingText, boardStats, mapOptions, parseBoardView, pickedText, registrationInfo, staffMapLayout, type BoardView } from '@/services/staffMap'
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
 * 点玩家直接打开操作菜单（换桌、结账、绑定等），菜单里可以再选几位一起操作；长按玩家拖到另一张桌卡也能换桌。
 * S8a：桌况变化通过实时信号即时刷新，另每 30 秒兜底刷新；计时只显示时长，费用由后端结账时计算。
 * S7a：空闲桌在预留窗口内显示"已预定 HH:MM · N 人"。
 * S14d：平面图（按门店地图摆桌，可切楼层）/ 列表两种视图；四格统计；多选深色浮条；点有人的桌弹出桌位卡。
 */
export default function S01Tables() {
  usePageView('S-01')
  const { t } = useT()
  const { session, can } = useSession({ staff: true })
  const [board, setBoard] = useState<Board>()
  const [offset, setOffset] = useState(0)
  const [mapWidth, setMapWidth] = useState(0)
  const boardReady = !!board
  useEffect(() => {
    let alive = true
    const measure = async () => {
      const [box] = await layout.measure('.s01__stats').catch(() => [])
      const [unit] = await layout.measure('.s01__unit').catch(() => [])
      if (alive && box && unit?.width) setMapWidth(100 * box.width / unit.width)
    }
    void measure()
    const unsubscribe = layout.onResize(() => { void measure() })
    return () => {
      alive = false
      unsubscribe()
    }
  }, [boardReady])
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
      setSheet((id) => b.tables.some((tb) => tb.table_id === id && tb.session_id) ? id : undefined)
      const alive = new Set(b.tables.flatMap((tb) => tb.seats.map((s) => s.id)))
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
  const tableOf = (id: string) => tables.find((tb) => tb.table_id === id)

  const pick = (tb: BoardTable, s: BoardSeat): PickedSeat => ({ id: s.id, tableId: tb.table_id, name: seatName(s) })

  const doMove = async (seats: PickedSeat[], targetId: string) => {
    const target = tableOf(targetId)
    if (!target) return
    const moving = seats.filter((s) => s.tableId !== targetId)
    const emptied = tables.filter((tb) => tb.seats.length && tb.seats.every((s) => moving.some((m) => m.id === s.id))).map((tb) => tb.code)
    const text = moveText(
      seats,
      targetId,
      { code: target.code, free: !target.session_id, activeCount: target.seats.length, capacity: target.capacity },
      emptied
    )
    if (!text) return toast(t('已在这张桌'))
    if (target.service_status === 'MAINTENANCE') return toast(t('该桌停用中'))
    if (!(await confirm(t('换桌'), text))) return
    try {
      const out = await ses.move(
        moving.map((s) => s.id),
        targetId
      )
      toast(out.released_session_ids.length ? t('已换桌，原桌已释放') : t('已换桌'))
      setSelected([])
      setPicking(false)
      setMore(false)
      await load()
    } catch (e) {
      toast(errorText(e))
    }
  }

  const tapTable = (tb: BoardTable) => {
    if (picking) return doMove(selected, tb.table_id)
    if (tb.session_id) return setSheet(tb.table_id)
    if (tb.service_status === 'MAINTENANCE') return toast(t('该桌停用中'))
    if (canPlus(tb)) openRegister(tb)
  }

  const openRegister = (tb: BoardTable) =>
    nav.to(`${ROUTES.staff.S02Register}?table_id=${tb.table_id}&code=${tb.code}&capacity=${tb.capacity}`)

  const plusOne = async (tb: BoardTable) => {
    if (!session || !canPlus(tb)) return
    const store = pendingOf(session.user.id)
    const op = registerOp(tb.table_id)
    if (store.busy(op)) return toast(t('正在登记，请稍候'))
    // 上一次没收到结果：到登记页确认，不直接加人（S37）
    if (store.get(op)) return openRegister(tb)
    if (tb.held && !tb.session_id && !(await confirm(t('已预定'), t('此桌 {{time}} 已预定（{{n}} 人），确定继续登记？', { time: clockText(tb.held.start_at), n: tb.held.party_size })))) return
    try {
      track.track('staff_action', { action: 'quick_add' })
      const body: RegisterBody = { count: 1, identity_codes: [], reservation_id: null, party_id: null, confirm_held: !!tb.held }
      const out = await store.submit<RegisterBody, Session>(op, body, (b, key) => ses.register(tb.table_id, b, key))
      toast(out.over_capacity ? t('已登记 1 位，超过建议人数 {{n}}', { n: out.capacity }) : t('已登记 1 位'))
      await load()
    } catch (e) {
      toast(store.get(op) ? t('没有收到结果，再点一次加人去确认') : errorText(e))
    }
  }

  const tapSeat = (tb: BoardTable, s: BoardSeat) => {
    // 正在选目标桌或多选时，点玩家是加选或取消；否则点一位直接打开操作菜单
    if (picking || (selected.length && !more)) {
      const now = toggle(selected, pick(tb, s))
      if (!now.length) setPicking(false)
      return setSelected(now)
    }
    setSelected([pick(tb, s)])
    setMore(true)
  }

  const startDrag = (tb: BoardTable, s: BoardSeat, e: { touches?: Array<{ clientX: number; clientY: number }> }) => {
    const touch = e.touches?.[0]
    const me = pick(tb, s)
    const seats = selected.some((x) => x.id === s.id) ? selected : [me]
    toast(t('{{name}} 开始 {{time}} · 已 {{elapsed}}', { name: seatName(s), time: clockText(s.started_at), elapsed: elapsed(s.started_at, Date.now() + offset) }))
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

  const toggleService = async (tb: BoardTable) => {
    if (!reason.trim()) return toast(t('请填写原因'))
    setBusy(true)
    try {
      const next = tb.service_status === 'IN_SERVICE' ? 'MAINTENANCE' : 'IN_SERVICE'
      await call(`/api/v1/str/tables/${tb.table_id}/service`, {
        method: 'POST',
        body: { service_status: next, reason: reason.trim(), version: tb.version }
      })
      toast(next === 'MAINTENANCE' ? t('已停用') : t('已恢复'))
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
    const tb = tableOf(p.tableId)
    const s = tb?.seats.find((x) => x.id === p.id)
    return tb?.session_id && s
      ? [
          {
            id: s.id,
            label: s.label,
            nickname: s.nickname,
            bound: s.bound,
            sessionId: tb.session_id,
            startedAt: s.started_at,
            status: s.status,
            checkoutId: s.checkout_id
          }
        ]
      : []
  })

  const stats = boardStats(tables)
  const userId = session?.user.id ?? cachedUserId()
  const unsureCount = userId ? staffPending(pendingOf(userId)).length : 0
  const floors = map?.floors ?? []
  const floor = currentFloor(floors, floorPick)
  const layoutMap = map ? staffMapLayout(map.elements as unknown as MapElement[], floor, tables.map((tb) => tb.table_id), mapOptions(mapWidth)) : undefined
  const unplaced = layoutMap ? tables.filter((tb) => layoutMap.unplaced.includes(tb.table_id)) : tables
  const showMap = view === 'map' && !!layoutMap && layoutMap.tables.length + layoutMap.unplaced.length > 0
  const sheetTable = sheet ? tableOf(sheet) : undefined
  const canPlus = (tb: BoardTable) => registrationInfo(tb, 1, can).allowed

  const card = (tb: BoardTable, box?: { x: number; y: number; w: number; h: number; round: boolean }) => (
    <BoardTableCard
      key={tb.table_id}
      table={tb}
      offset={offset}
      selectedIds={selected.map((x) => x.id)}
      box={box}
      focus={sheet === tb.table_id}
      canPlus={canPlus(tb)}
      onTap={() => tapTable(tb)}
      onSeat={(s) => tapSeat(tb, s)}
      onSeatLong={(s, e) => startDrag(tb, s, e as never)}
      // 正在选目标桌时，点到桌上的按钮也算选这张桌，不登记新人
      onPlus={() => (picking ? doMove(selected, tb.table_id) : plusOne(tb))}
    >
      {!box && can('str.table.maintain') && !tb.session_id && editing !== tb.table_id && (
        <Text className='board-table__link' onClick={(e) => (e.stopPropagation(), setEditing(tb.table_id), setReason(''))}>
          {tb.service_status === 'MAINTENANCE' ? t('恢复') : t('停用')}
        </Text>
      )}
      {!box && editing === tb.table_id && (
        <View onClick={(e) => e.stopPropagation()}>
          <Input
            className='field'
            placeholder={tb.service_status === 'MAINTENANCE' ? t('恢复说明（必填）') : t('停用原因（必填）')}
            maxlength={200}
            value={reason}
            onInput={(e) => setReason(e.detail.value)}
          />
          <View className='row'>
            <Text className={`btn btn--primary btn--small ${busy ? 'btn--disabled' : ''}`} onClick={() => !busy && toggleService(tb)}>
              {t('确认')}
            </Text>
            <Text className='btn btn--ghost btn--small' onClick={() => setEditing(undefined)}>
              {t('取消')}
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
        <Text className='page__title s01__title'>{t('桌况')}</Text>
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
      <View className='s01__unit' style={{ width: layout.px(100), position: 'absolute', height: 0 }} />
      <View className='s01__stats'>
        <View className='s01__stat'>
          <Text className='muted'>{t('在店')}</Text>
          <Text className='s01__stat-value'>{t('{{count}} 人', { count: stats.people })}</Text>
        </View>
        <View className='s01__stat'>
          <Text className='muted'>{t('空桌')}</Text>
          <Text className='s01__stat-value'>
            {stats.free} / {stats.total}
          </Text>
        </View>
        <View className='s01__stat' onClick={() => nav.to(ROUTES.staff.S10Reservations)}>
          <Text className='muted'>{t('待到店')}</Text>
          <Text className='s01__stat-value'>{waiting === undefined ? '—' : t('{{count}} 组', { count: waiting })}</Text>
        </View>
        <View className='s01__stat' onClick={() => nav.to(ROUTES.staff.S05Games)}>
          <Text className='muted'>{t('待归位')}</Text>
          <Text className={`s01__stat-value ${reshelve ? 's01__stat-value--warn' : ''}`}>{reshelve === undefined ? '—' : t('{{count}} 盒', { count: reshelve })}</Text>
        </View>
      </View>
      {unsureCount > 0 && (
        <View className='note note--warn s01__unsure' onClick={() => nav.switchTab(ROUTES.staff.S07Checkout)}>
          <Text>{t('有 {{n}} 项操作没有收到结果，去核对', { n: unsureCount })} ›</Text>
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
              const tb = tableOf(b.ref_id ?? '')
              return tb ? card(tb, b) : null
            })}
          </View>
        </ScrollView>
      )}
      {showMap && (
        <View className='s01-legend'>
          {[
            ['free', dictLabel('str.floor_status', 'FREE')],
            ['busy', dictLabel('str.floor_status', 'BUSY')],
            ['held', dictLabel('str.floor_status', 'HELD')],
            ['alert', t('超员 / 结账中')],
            ['off', dictLabel('str.floor_status', 'OFF')]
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
            <Text>{t('同桌越早入座越深')}</Text>
          </View>
        </View>
      )}
      {showMap && unplaced.length > 0 && <Text className='card__title'>{t('没摆进地图的桌')}</Text>}
      <View className='board'>{(showMap ? unplaced : tables).map((tb) => card(tb))}</View>

      {picking ? (
        <View className='seat-bar seat-bar--above'>
          <View className='seat-bar__text'>
            <View>{t('移动 {{n}} 位：请点目标桌', { n: selected.length })}</View>
            <View className='seat-bar__sub'>{t('还可以点其他玩家一起移')}</View>
          </View>
          <Text className='seat-bar__btn' onClick={() => setPicking(false)}>
            {t('取消')}
          </Text>
        </View>
      ) : (
        <SeatMenu
          seats={opSeats}
          can={can}
          offset={offset}
          open={more}
          onOpen={setMore}
          text={pickedText(selected, (id) => tableOf(id)?.short_code ?? '')}
          above
          onMove={() => (setMore(false), setPicking(true))}
          onClear={() => (setSelected([]), setMore(false))}
          onDone={() => (setSelected([]), setMore(false), load())}
        />
      )}
      {drag && (
        <View className='drag-ghost' style={{ left: `${drag.x}px`, top: `${drag.y}px` }}>
          <Text>{drag.seats.map((s) => s.name).join(t('、'))}</Text>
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
                  {sheetTable.locked_at ? `${t('锁桌 {{time}}', { time: clockText(sheetTable.locked_at) })} · ` : ''}
                  {bindingText(sheetTable.seats.map((x) => x.bound))}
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
              {canPlus(sheetTable) && quick(t('+1 计时'), 'plus', () => (setSheet(undefined), plusOne(sheetTable)))}
              {canPlus(sheetTable) && quick(t('多人登记'), 'list', () => (setSheet(undefined), openRegister(sheetTable)))}
              {quick(t('登记桌游'), 'box', () => nav.to(`${ROUTES.staff.S05Games}?pick=${sheetTable.table_id}&code=${sheetTable.code}`))}
              {quick(t('点单'), 'cup', () => {
                // 定稿 S-01 点桌：一位玩家直接代点；多位进会话详情选人
                const only = sheetTable.seats.length === 1 ? sheetTable.seats[0] : undefined
                nav.to(only ? `${ROUTES.staff.S10Order}?seat=${only.id}&label=${encodeURIComponent(seatName(only))}` : `${ROUTES.staff.S03Session}?id=${sheetTable.session_id}`)
              })}
              {quick(t('换 / 合 / 拆'), 'refresh', () => nav.to(`${ROUTES.staff.S03Session}?id=${sheetTable.session_id}`))}
              {quick(t('改开始时间'), 'clock', () => nav.to(`${ROUTES.staff.S03Session}?id=${sheetTable.session_id}`))}
              {quick(t('呼叫记录'), 'bell', () => nav.to(ROUTES.staff.S08Messages))}
              {quick(t('详情'), 'list', () => nav.to(`${ROUTES.staff.S03Session}?id=${sheetTable.session_id}`))}
              {can('ses.checkout.assist') &&
                quick(
                  t('整桌结账'),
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
