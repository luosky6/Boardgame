import { Button, Text, View } from '@tarojs/components'
import { useDidHide, useDidShow, useRouter } from '@tarojs/taro'
import { useCallback, useEffect, useRef, useState } from 'react'
import { confirm, nav, toast } from '@/adapters'
import Elapsed from '@/components/Elapsed'
import SeatOps, { type OpSeat } from '@/components/SeatOps'
import { useSession } from '@/hooks/useSession'
import { ROUTES } from '@/routes'
import { errorText } from '@/services/api'
import { moveText } from '@/services/board'
import { placement, type Placement } from '@/services/games'
import { markSeen, seatName, ses, type BoardTable, type Session } from '@/services/ses'
import { clockOffset, clockText } from '@/services/timer'
import { usePageView } from '@/hooks/usePageView'

const POLL_MS = 10000

const EVENT_TEXT: Record<string, string> = {
  ADDED: '登记',
  BOUND: '绑定',
  UNBOUND: '解除绑定',
  NOTE_CHANGED: '备注',
  REMOVED: '移除',
  MOVED_IN: '换入',
  MOVED_OUT: '换出',
  START_CORRECTED: '修正开始时间',
  QUOTED: '结账',
  QUOTE_CANCELLED: '取消结账',
  CLOSED: '结束'
}

/**
 * S-03 本桌玩家（S4 spec §4.3）：玩家列表、逐人或多人操作、整桌加人 / 换桌、时间线。
 * 打开即视为已看过（清除"新"标记）。
 */
export default function S03Session() {
  usePageView('S-03')
  const { params } = useRouter()
  const id = params.id ?? ''
  const { can } = useSession({ staff: true })
  const [data, setData] = useState<Session>()
  const [offset, setOffset] = useState(0)
  const [selected, setSelected] = useState<string[]>([])
  const [targets, setTargets] = useState<BoardTable[]>()
  const [games, setGames] = useState<Placement[]>([])
  const timer = useRef<ReturnType<typeof setInterval>>()

  const load = useCallback(async () => {
    if (!id) return
    try {
      const s = await ses.session(id)
      setOffset(clockOffset(s.server_time))
      setData(s)
      const active = s.seats.filter((x) => x.status === 'ACTIVE' || x.status === 'QUOTED')
      markSeen(s.id, active)
      setSelected((sel) => sel.filter((x) => active.some((a) => a.id === x)))
      // 没有 gam.placement.manage 时接口 403，按空列表处理（卡片也不显示）
      setGames(s.status === 'OPEN' ? await placement.ofTable(s.table_id).catch(() => []) : [])
    } catch (e) {
      toast(errorText(e))
    }
  }, [id])

  const reshelve = async (g: Placement) => {
    if (!(await confirm('归位', `${g.title_name}（${g.copy_code}）已放回货架？`))) return
    try {
      await placement.reshelve([g.copy_id])
      toast('已归位')
      load()
    } catch (e) {
      toast(errorText(e))
    }
  }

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
  useEffect(() => stop, [])

  const active = data?.seats.filter((s) => s.status === 'ACTIVE' || s.status === 'QUOTED') ?? []
  const released = data?.status === 'RELEASED'
  const opSeats: OpSeat[] = active
    .filter((s) => selected.includes(s.id))
    .map((s) => ({
      id: s.id,
      label: s.label,
      nickname: s.nickname,
      bound: !!s.user_id,
      sessionId: s.table_session_id,
      startedAt: s.started_at,
      status: s.status
    }))

  const pickTarget = async () => {
    try {
      const b = await ses.board()
      setTargets(b.tables.filter((t) => t.table_id !== data?.table_id && t.service_status === 'IN_SERVICE'))
    } catch (e) {
      toast(errorText(e))
    }
  }

  const moveTo = async (t: BoardTable) => {
    if (!data) return
    const ids = selected.length ? selected : active.map((s) => s.id)
    const seats = active
      .filter((s) => ids.includes(s.id))
      .map((s) => ({ id: s.id, tableId: data.table_id, name: seatName(s) }))
    const text = moveText(
      seats,
      t.table_id,
      { code: t.code, free: !t.session_id, activeCount: t.seats.length, capacity: t.capacity },
      seats.length === active.length ? [data.table_code] : []
    )
    if (!text || !(await confirm('换桌', text))) return
    try {
      const out = await ses.move(ids, t.table_id)
      setTargets(undefined)
      setSelected([])
      if (out.released_session_ids.includes(data.id)) {
        toast('已换桌，原桌已释放')
        nav.redirect(`${ROUTES.staff.S03Session}?id=${out.target.id}`)
      } else {
        toast('已换桌')
        await load()
      }
    } catch (e) {
      toast(errorText(e))
    }
  }

  const label = (seatId: string) => data?.seats.find((s) => s.id === seatId)?.label ?? ''

  if (!data) return <View className='page muted'>加载中…</View>
  return (
    <View className='page'>
      <View className='row'>
        <Text className='page__title'>{data.table_code}</Text>
        <Text className={data.over_capacity ? 'error' : 'muted'}>
          {data.active_count}/{data.capacity} 人
        </Text>
      </View>
      {released && <Text className='error'>本桌已释放（{data.release_reason}）</Text>}
      {!released && <Text className='muted'>锁桌 {clockText(data.locked_at)} · 选中玩家后可结账</Text>}
      {active.map((s) => {
        const chosen = selected.includes(s.id)
        return (
          <View
            key={s.id}
            className='card'
            style={chosen ? { border: '2px solid #f59e0b' } : undefined}
            onClick={() => setSelected(chosen ? selected.filter((x) => x !== s.id) : [...selected, s.id])}
          >
            <View className='row'>
              <Text>
                {s.label}
                {s.nickname ? ` · ${s.nickname}` : ' · 访客'}
                {s.user_code ? `（${s.user_code}）` : ''}
              </Text>
              {s.status === 'QUOTED' ? <Text className='muted'>结账中</Text> : <Elapsed startedAt={s.started_at} offset={offset} />}
            </View>
            <Text className='muted'>
              开始 {clockText(s.started_at)}
              {s.bound_by ? ` · ${s.bound_by === 'USER' ? '顾客自助绑定' : '店员绑定'}` : ''}
              {s.note ? ` · ${s.note}` : ''}
            </Text>
          </View>
        )
      })}
      {!released && (
        <View className='row'>
          <Button size='mini' onClick={() => setSelected(selected.length === active.length ? [] : active.map((s) => s.id))}>
            {selected.length === active.length ? '取消全选' : '全选'}
          </Button>
          {can('ses.seat.add') && (
            <Button
              size='mini'
              onClick={() =>
                nav.to(`${ROUTES.staff.S02Register}?table_id=${data.table_id}&code=${data.table_code}&capacity=${data.capacity}`)
              }
            >
              加人
            </Button>
          )}
          {can('ses.seats.move') && active.length > 0 && (
            <Button size='mini' onClick={pickTarget}>
              {selected.length ? `换桌（${selected.length} 位）` : '整桌换桌'}
            </Button>
          )}
        </View>
      )}
      {targets && (
        <View className='card'>
          <Text className='card__title'>选择目标桌</Text>
          {targets.map((t) => (
            <View key={t.table_id} className='row' onClick={() => moveTo(t)}>
              <Text>{t.code}</Text>
              <Text className='muted'>
                {t.session_id ? `${t.seats.length}/${t.capacity} 人` : '空闲'}
              </Text>
            </View>
          ))}
          <Button size='mini' onClick={() => setTargets(undefined)}>
            取消
          </Button>
        </View>
      )}
      <SeatOps seats={opSeats} can={can} offset={offset} onDone={() => (setSelected([]), load())} />
      {!released && can('gam.placement.manage') && (
        <View className='card'>
          <Text className='card__title'>在桌桌游</Text>
          {games.length === 0 && <Text className='muted'>还没有登记桌游</Text>}
          {games.map((g) => (
            <View key={g.id} className='row'>
              <Text onClick={() => nav.to(`${ROUTES.staff.S06Copy}?id=${g.copy_id}`)}>
                {g.title_name} <Text className='muted'>{g.copy_code}</Text>
              </Text>
              {can('gam.reshelve') && (
                <Button size='mini' onClick={() => reshelve(g)}>
                  归位
                </Button>
              )}
            </View>
          ))}
          <Button size='mini' onClick={() => nav.to(`${ROUTES.staff.S05Games}?pick=${data.table_id}&code=${data.table_code}`)}>
            登记桌游
          </Button>
        </View>
      )}
      <View className='card'>
        <Text className='card__title'>时间线</Text>
        {(data.timeline ?? []).map((ev, i) => (
          <View key={i} className='row'>
            <Text className='muted'>{clockText(ev.occurred_at)}</Text>
            <Text>
              {label(ev.seat_id)} {EVENT_TEXT[ev.type] ?? ev.type}
            </Text>
          </View>
        ))}
      </View>
      <Button onClick={() => nav.backOr(ROUTES.staff.S01Tables)}>返回桌况</Button>
    </View>
  )
}
