import { Text, View } from '@tarojs/components'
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
import { isNewSeat, markSeen, seatName, ses, type BoardTable, type Session } from '@/services/ses'
import { clockOffset, clockText } from '@/services/timer'
import { usePageView } from '@/hooks/usePageView'
import MessageBell from '@/components/MessageBell'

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
  // 打开前就有的"新绑定"标记：markSeen 会清掉，所以先记下来，本次打开期间一直显示
  const [fresh, setFresh] = useState<string[]>([])
  const timer = useRef<ReturnType<typeof setInterval>>()

  const load = useCallback(async () => {
    if (!id) return
    try {
      const s = await ses.session(id)
      setOffset(clockOffset(s.server_time))
      setData(s)
      const active = s.seats.filter((x) => x.status === 'ACTIVE' || x.status === 'QUOTED')
      const neu = active.filter((x) => isNewSeat(s.id, { id: x.id, bound: !!x.user_id })).map((x) => x.id)
      if (neu.length) setFresh((f) => [...new Set([...f, ...neu])])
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

  useEffect(() => {
    if (data) void nav.setTitle(data.table_code)
  }, [data])

  const label = (seatId: string) => data?.seats.find((s) => s.id === seatId)?.label ?? ''

if (!data) return <View className='page muted'>加载中…</View>
  const members = active.filter((s) => !!s.user_id).length
  const allOn = active.length > 0 && selected.length === active.length
  return (
    <View className='page'>
      <MessageBell />
      {/* 定稿 S-03：顶栏标题就是桌号（见下方 setTitle），这里一行说明 + 右侧状态胶囊 */}
      <View className='head s03-head'>
        {released ? (
          <Text className='head__sub error'>本桌已释放（{data.release_reason}）</Text>
        ) : (
          <Text className='head__sub'>
            锁桌 {clockText(data.locked_at)} · {data.active_count}/{data.capacity} 人（已绑定 {members}，访客 {active.length - members}）
          </Text>
        )}
        {released ? (
          <Text className='tag'>已释放</Text>
        ) : data.over_capacity ? (
          <Text className='tag tag--danger'>超员</Text>
        ) : (
          <Text className='tag tag--brand'>使用中</Text>
        )}
      </View>
      {active.length > 0 && (
        <View className='list'>
          <View className='list__head'>
            <Text>玩家</Text>
            {!released && (
              <Text className='muted' onClick={() => setSelected(allOn ? [] : active.map((s) => s.id))}>
                {allOn ? '取消全选' : '全选'}
              </Text>
            )}
          </View>
          {active.map((s) => {
            const chosen = selected.includes(s.id)
            return (
              <View
                key={s.id}
                className='list__row'
                style={chosen ? { background: 'var(--color-brand-light)', margin: '0 -16px', padding: '12px 16px' } : undefined}
                onClick={() => setSelected(chosen ? selected.filter((x) => x !== s.id) : [...selected, s.id])}
              >
                <Text className={`avatar ${s.user_id ? '' : 'avatar--guest'}`}>{s.user_id ? (s.nickname || s.label).slice(0, 1) : '访'}</Text>
                <View className='list__main'>
                  <View>
                    <Text className='list__title'>{s.nickname ? s.nickname : `访客 ${s.label}`}</Text>
                    {s.user_id && <Text className='tag tag--brand'>{s.label}</Text>}
                    {fresh.includes(s.id) && <Text className='tag tag--warning'>新绑定</Text>}
                    {s.status === 'QUOTED' && <Text className='tag tag--danger'>结账中</Text>}
                  </View>
                  <Text className='muted'>
                    {clockText(s.started_at)} 开始
                    {s.bound_by ? ` · ${s.bound_by === 'USER' ? '顾客自助绑定' : '店员绑定'}` : ''}
                    {s.note ? ` · 备注：${s.note}` : ''}
                  </Text>
                </View>
                {s.status !== 'QUOTED' && <Elapsed startedAt={s.started_at} offset={offset} />}
              </View>
            )
          })}
        </View>
      )}
      {!released && (
        <View className='ops'>
          {can('ses.seat.add') && (
            <Text
              className='btn btn--soft'
              onClick={() =>
                nav.to(`${ROUTES.staff.S02Register}?table_id=${data.table_id}&code=${data.table_code}&capacity=${data.capacity}`)
              }
            >
              入桌登记
            </Text>
          )}
          {can('ses.seats.move') && active.length > 0 && (
            <Text className='btn btn--ghost' onClick={pickTarget}>
              {selected.length ? `换桌（${selected.length} 位）` : '换桌 / 合桌 / 拆桌'}
            </Text>
          )}
        </View>
      )}
      {targets && (
        <View className='list'>
          <View className='list__head'>
            <Text>选择目标桌</Text>
            <Text className='muted' onClick={() => setTargets(undefined)}>
              取消
            </Text>
          </View>
          {targets.map((t) => (
            <View key={t.table_id} className='list__row' onClick={() => moveTo(t)}>
              <Text className='list__main list__title'>{t.code}</Text>
              <Text className='muted'>{t.session_id ? `${t.seats.length}/${t.capacity} 人` : '空闲'}</Text>
            </View>
          ))}
        </View>
      )}
      {selected.length === 0 && !released && active.length > 0 && <View className='note'>点玩家选中后可结账、修正开始时间、绑定或移除。</View>}
      <SeatOps seats={opSeats} can={can} offset={offset} onDone={() => (setSelected([]), load())} />
      {!released && can('gam.placement.manage') && (
        <View className='list'>
          <View className='list__head'>
            <Text>本桌桌游</Text>
            <Text className='muted' onClick={() => nav.to(`${ROUTES.staff.S05Games}?pick=${data.table_id}&code=${data.table_code}`)}>
              登记桌游
            </Text>
          </View>
          {games.length === 0 && (
            <View className='list__row'>
              <Text className='muted'>还没有登记桌游</Text>
            </View>
          )}
          {games.map((g) => (
            <View key={g.id} className='list__row'>
              <Text className='cover'>{g.title_name.slice(0, 1)}</Text>
              <View className='list__main' onClick={() => nav.to(`${ROUTES.staff.S06Copy}?id=${g.copy_id}`)}>
                <Text className='list__title'>{g.title_name}</Text>
                <Text className='muted'>{g.copy_code}</Text>
              </View>
              {can('gam.reshelve') && (
                <Text className='btn btn--ghost btn--small' onClick={() => reshelve(g)}>
                  归位
                </Text>
              )}
            </View>
          ))}
        </View>
      )}
      <View className='list'>
        <View className='list__head'>
          <Text>时间线</Text>
        </View>
        <View style={{ paddingTop: '8px' }}>
          {(data.timeline ?? [])
            .slice()
            .reverse()
            .map((ev, i) => (
              <View key={i} className='timeline__item'>
                <Text className='timeline__title'>
                  {clockText(ev.occurred_at)} {label(ev.seat_id)} {EVENT_TEXT[ev.type] ?? ev.type}
                </Text>
              </View>
            ))}
        </View>
      </View>
      <Text className='btn btn--ghost' onClick={() => nav.backOr(ROUTES.staff.S01Tables)}>
        返回桌况
      </Text>
    </View>
  )
}
