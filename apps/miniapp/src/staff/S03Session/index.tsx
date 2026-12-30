import { dictLabel } from '@boardgame/labels'
import { Text, View } from '@tarojs/components'
import { useDidHide, useDidShow, useRouter } from '@tarojs/taro'
import { useCallback, useEffect, useRef, useState } from 'react'
import { confirm, nav, toast } from '@/adapters'
import { N_, useT } from '@/i18n'
import Elapsed from '@/components/Elapsed'
import SeatMenu from '@/components/SeatMenu'
import type { OpSeat } from '@/components/SeatOps'
import { useSession } from '@/hooks/useSession'
import { ROUTES } from '@/routes'
import { errorText } from '@/services/api'
import { moveText } from '@/services/board'
import { placement, type Placement } from '@/services/games'
import { rules } from '@/services/rules'
import { isNewSeat, markSeen, seatName, ses, type BoardTable, type Session } from '@/services/ses'
import { bindingText } from '@/services/staffMap'
import { clockOffset, clockText, seatMark } from '@/services/timer'
import { usePageView } from '@/hooks/usePageView'
import './index.scss'

const POLL_MS = 10000

const EVENT_TEXT: Record<string, string> = {
  ADDED: N_('登记'),
  BOUND: N_('绑定'),
  UNBOUND: N_('解除绑定'),
  NOTE_CHANGED: N_('备注'),
  REMOVED: N_('移除'),
  MOVED_IN: N_('换入'),
  MOVED_OUT: N_('换出'),
  START_CORRECTED: N_('修正开始时间'),
  QUOTED: N_('结账'),
  QUOTE_CANCELLED: N_('取消结账'),
  CLOSED: N_('结束')
}

/**
 * S-03 本桌玩家（S4 spec §4.3）：玩家列表、逐人或多人操作、整桌加人 / 换桌、时间线。
 * 打开即视为已看过（清除"新"标记）。
 */
export default function S03Session() {
  usePageView('S-03')
  const { t } = useT()
  const { params } = useRouter()
  const id = params.id ?? ''
  const { session, can } = useSession({ staff: true })
  const [data, setData] = useState<Session>()
  const [offset, setOffset] = useState(0)
  const [selected, setSelected] = useState<string[]>([])
  const [menu, setMenu] = useState(false)
  const [targets, setTargets] = useState<BoardTable[]>()
  const [games, setGames] = useState<Placement[]>([])
  const [helper, setHelper] = useState(false)
  // 记住本次打开时的新登记或新绑定，解绑时清除对应的标记
  const [fresh, setFresh] = useState<string[]>([])
  const timer = useRef<ReturnType<typeof setInterval>>()

  const load = useCallback(async () => {
    if (!id) return
    try {
      const s = await ses.session(id)
      setOffset(clockOffset(s.server_time))
      setData(s)
      const active = s.seats.filter((x) => x.status === 'ACTIVE' || x.status === 'QUOTED')
      const marked = active.map((x) => ({
        key: seatMark(x.id, !!x.user_id),
        fresh: isNewSeat(s.id, { id: x.id, bound: !!x.user_id })
      }))
      setFresh((prior) => marked.filter((x) => x.fresh || prior.includes(x.key)).map((x) => x.key))
      markSeen(s.id, active)
      setSelected((sel) => sel.filter((x) => active.some((a) => a.id === x)))
      // 没有 gam.placement.manage 时接口 403，按空列表处理（卡片也不显示）
      setGames(s.status === 'OPEN' ? await placement.ofTable(s.table_id).catch(() => []) : [])
    } catch (e) {
      toast(errorText(e))
    }
  }, [id])

  // S24a：有规则资料才显示「查规则」
  useEffect(() => {
    if (!can('rul.ask')) return
    rules
      .games()
      .then((r) => setHelper(r.games.length > 0))
      .catch(() => undefined)
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [session])

  const reshelve = async (g: Placement) => {
    if (!(await confirm(t('归位'), t('{{title}}（{{code}}）已放回货架？', { title: g.title_name, code: g.copy_code })))) return
    try {
      await placement.reshelve([g.copy_id])
      toast(t('已归位'))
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

  /** 正在选目标桌或多选时，点玩家是加选或取消；否则点一位直接打开操作菜单 */
  const tapSeat = (seatId: string) => {
    if (targets || (selected.length && !menu)) {
      const now = selected.includes(seatId) ? selected.filter((x) => x !== seatId) : [...selected, seatId]
      // 一位都不选时，目标桌列表表示整桌移动：取消最后一位就收起列表，免得误移整桌
      if (!now.length) setTargets(undefined)
      return setSelected(now)
    }
    setSelected([seatId])
    setMenu(true)
  }

  const pickTarget = async () => {
    try {
      const b = await ses.board()
      setTargets(b.tables.filter((tb) => tb.table_id !== data?.table_id && tb.service_status === 'IN_SERVICE'))
    } catch (e) {
      toast(errorText(e))
    }
  }

  const moveTo = async (tb: BoardTable) => {
    if (!data) return
    const ids = selected.length ? selected : active.map((s) => s.id)
    const seats = active
      .filter((s) => ids.includes(s.id))
      .map((s) => ({ id: s.id, tableId: data.table_id, name: seatName(s) }))
    const text = moveText(
      seats,
      tb.table_id,
      { code: tb.code, free: !tb.session_id, activeCount: tb.seats.length, capacity: tb.capacity },
      seats.length === active.length ? [data.table_code] : []
    )
    if (!text || !(await confirm(t('换桌'), text))) return
    try {
      const out = await ses.move(ids, tb.table_id)
      setTargets(undefined)
      setSelected([])
      if (out.released_session_ids.includes(data.id)) {
        toast(t('已换桌，原桌已释放'))
        nav.redirect(`${ROUTES.staff.S03Session}?id=${out.target.id}`)
      } else {
        toast(t('已换桌'))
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

  if (!data) return <View className='page muted'>{t('加载中…')}</View>
  const allOn = active.length > 0 && selected.length === active.length
  return (
    <View className='page'>
      {/* 定稿 S-03：顶栏标题就是桌号（见下方 setTitle），这里一行说明 + 右侧状态胶囊 */}
      <View className='head s03-head'>
        {released ? (
          <Text className='head__sub error'>{t('本桌已释放（{{reason}}）', { reason: data.release_reason })}</Text>
        ) : (
          <Text className='head__sub'>
            {t('锁桌 {{time}}', { time: clockText(data.locked_at) })} ·{' '}
            {bindingText(active.map((s) => !!s.user_id))}
          </Text>
        )}
        {released ? (
          <Text className='tag'>{t('已释放')}</Text>
        ) : data.over_capacity ? (
          <Text className='tag tag--danger'>{t('超员')}</Text>
        ) : (
          <Text className='tag tag--brand'>{dictLabel('str.floor_status', 'BUSY')}</Text>
        )}
      </View>
      {active.length > 0 && (
        <View className='list'>
          <View className='list__head'>
            <Text>{t('玩家')}</Text>
            {!released && (
              <Text className='muted' onClick={() => (setMenu(false), setSelected(allOn ? [] : active.map((s) => s.id)))}>
                {allOn ? t('取消全选') : t('全选')}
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
                onClick={() => tapSeat(s.id)}
              >
                <Text className={`avatar ${s.user_id ? '' : 'avatar--guest'}`}>{s.user_id ? (s.nickname || s.label).slice(0, 1) : t('访')}</Text>
                <View className='list__main'>
                  <View>
                    <Text className='list__title'>{s.user_id ? s.nickname || s.user_code || t('已绑定') : t('访客 {{label}}', { label: s.label })}</Text>
                    {s.user_id && <Text className='tag tag--brand'>{s.label}</Text>}
                    {fresh.includes(seatMark(s.id, !!s.user_id)) && <Text className='s03-new'>{s.user_id ? t('新绑定') : t('新登记')}</Text>}
                    {s.status === 'QUOTED' && <Text className='tag tag--danger'>{t('结账中')}</Text>}
                  </View>
                  <Text className='muted'>
                    {t('{{time}} 开始', { time: clockText(s.started_at) })}
                    {' · '}{s.user_id ? (s.bound_by === 'USER' ? t('顾客自助绑定') : t('店员绑定')) : t('未绑定')}
                    {s.note ? ` · ${t('备注：{{note}}', { note: s.note })}` : ''}
                  </Text>
                </View>
                {s.status !== 'QUOTED' && (
                  <View className='s03-elapsed'>
                    <Elapsed className='s03-elapsed__time' startedAt={s.started_at} offset={offset} />
                    <Text className='s03-elapsed__arrow'>›</Text>
                  </View>
                )}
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
              {t('入桌登记')}
            </Text>
          )}
          {can('ses.seats.move') && active.length > 0 && (
            <Text className='btn btn--ghost' onClick={pickTarget}>
              {selected.length ? t('换桌（{{n}} 位）', { n: selected.length }) : t('换桌 / 合桌 / 拆桌')}
            </Text>
          )}
        </View>
      )}
      {targets && (
        <View className='list'>
          <View className='list__head'>
            <View>
              <View>{selected.length ? t('移动 {{n}} 位：请点目标桌', { n: selected.length }) : t('整桌移动：请点目标桌')}</View>
              <View className='muted'>{selected.length ? t('还可以点其他玩家一起移') : t('只移几位时，先在上面点玩家')}</View>
            </View>
            <Text className='muted' onClick={() => setTargets(undefined)}>
              {t('取消')}
            </Text>
          </View>
          {targets.map((tb) => (
            <View key={tb.table_id} className='list__row' onClick={() => moveTo(tb)}>
              <Text className='list__main list__title'>{tb.code}</Text>
              <Text className='muted'>{tb.session_id ? t('{{seats}}/{{cap}} 人', { seats: tb.seats.length, cap: tb.capacity }) : dictLabel('str.floor_status', 'FREE')}</Text>
            </View>
          ))}
        </View>
      )}
      {!targets && (
        <SeatMenu
          seats={opSeats}
          can={can}
          offset={offset}
          open={menu}
          onOpen={setMenu}
          text={t('已选 {{n}} 位', { n: selected.length })}
          onMove={() => (setMenu(false), void pickTarget())}
          onClear={() => (setSelected([]), setMenu(false))}
          onDone={() => (setSelected([]), setMenu(false), load())}
        />
      )}
      {!released && can('gam.placement.manage') && (
        <View className='list'>
          <View className='list__head'>
            <Text>{t('本桌桌游')}</Text>
            {helper && (
              <Text className='s03-rules' onClick={() => nav.to(`${ROUTES.staff.S18Rules}?table_id=${data.table_id}`)}>
                {t('查规则 ›')}
              </Text>
            )}
          </View>
          {games.length === 0 && (
            <View className='list__row'>
              <Text className='muted'>{t('还没有登记桌游')}</Text>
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
                <Text className='btn btn--ghost btn--small s03-reshelve' onClick={() => reshelve(g)}>
                  {t('归位')}
                </Text>
              )}
            </View>
          ))}
        </View>
      )}
      <View className='list'>
        <View className='list__head'>
          <Text>{t('时间线')}</Text>
        </View>
        <View style={{ paddingTop: '8px' }}>
          {(data.timeline ?? [])
            .slice()
            .reverse()
            .map((ev, i) => (
              <View key={i} className='timeline__item'>
                <Text className='timeline__title'>
                  {clockText(ev.occurred_at)} {label(ev.seat_id)} {t(EVENT_TEXT[ev.type] ?? ev.type)}
                </Text>
              </View>
            ))}
        </View>
      </View>
    </View>
  )
}
