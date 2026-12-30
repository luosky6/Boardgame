import { dictLabel } from '@boardgame/labels'
import { useQuery } from '@tanstack/react-query'
import { useMemo, useState, type KeyboardEvent, type ReactNode } from 'react'
import { useNavigate } from 'react-router'
import { Button, Card, Select, Space, Table, Tooltip, Typography } from 'tdesign-react'
import { api, errorText, unwrap, type Schemas } from '../../api'
import { fmtMonthDay, fmtTime, N_, t, tt, useT } from '../../i18n'
import { loadState, sumKnown, type LoadState } from '../../loadState'
import { yuan } from '../../money'
import { useRecentDays, useToday } from '../../businessDay'
import { LimitedRangePicker } from '../../components/LimitedRangePicker'
import { clampRange, useReportMaxDays } from '../../limits'
import { shift } from '../../rangeLimit'
import { OrderDrawer } from '../finance/OrderDrawer'
import { StoreMap3D } from '../../components/StoreMap3D'
import './overview.css'
import { MiniChart } from './Chart'

type Period = Schemas['Period']
type Def = Schemas['MetricDef']

const pct = (v: number | null | undefined) => (v === null || v === undefined ? '—' : `${(v * 100).toFixed(1)}%`)
const num = (v: number | null | undefined, withUnit?: (s: string) => string) => {
  if (v === null || v === undefined) return '—'
  const s = Number.isInteger(v) ? String(v) : v.toFixed(v >= 10 ? 1 : 2)
  return withUnit ? withUnit(s) : s
}

/** 本期相对上期的变化（上期为 0 或缺失时不显示） */
function change(cur: number | null | undefined, prev: number | null | undefined): ReactNode {
  if (cur === null || cur === undefined || !prev) return null
  const d = (cur - prev) / Math.abs(prev)
  if (Math.abs(d) < 0.0005) return <Typography.Text theme='secondary'>{t('持平')}</Typography.Text>
  return <Typography.Text theme='secondary'>{`${d > 0 ? '↑' : '↓'} ${(Math.abs(d) * 100).toFixed(1)}%`}</Typography.Text>
}

function Tile({ code, defs, value, cur, prev, note }: { code: string; defs: Map<string, Def>; value: string; cur?: number | null; prev?: number | null; note?: string }) {
  const def = defs.get(code)
  return (
    <div style={{ minWidth: 132, padding: '8px 12px', border: '1px solid var(--td-component-stroke)', borderRadius: 6 }}>
      <Tooltip content={def ? `${tt(def.definition)}（v${def.version}）` : code}>
        <Typography.Text theme='secondary' style={{ cursor: 'help', borderBottom: '1px dashed var(--td-component-stroke)' }}>
          {def ? tt(def.name) : code}
        </Typography.Text>
      </Tooltip>
      <div style={{ fontSize: 20, fontWeight: 600, margin: '4px 0' }}>{value}</div>
      <div style={{ minHeight: 20 }}>{note ? <Typography.Text theme='secondary'>{note}</Typography.Text> : change(cur, prev)}</div>
    </div>
  )
}

/** 定稿 M-01 顶部五张指标卡：标签 12px 灰、数值 26px 粗（等宽数字）、说明 12px 灰 */
function Kpi({ label, value, sub, tone }: { label: string; value: string; sub?: string; tone?: 'brand' | 'warn' }) {
  return (
    <div className='m01-kpi'>
      <div className='m01-kpi__label'>{label}</div>
      <div className={`m01-kpi__value${tone ? ` m01-kpi__value--${tone}` : ''}`}>{value}</div>
      <div className='m01-kpi__sub'>{sub ?? '\u00a0'}</div>
    </div>
  )
}

/** 数字下面的说明：没读出来、没有权限、旧数据时先说这个（S47） */
function stateText(s: LoadState): string | undefined {
  if (s === 'failed') return t('没有读出来')
  if (s === 'denied') return t('没有权限查看')
  if (s === 'stale') return t('没有更新成功，可能不是最新')
  return undefined
}

/** 一部分的数量；不知道时写原因 */
function partText(s: LoadState, n: number): string {
  if (s === 'denied') return t('无权限')
  if (s === 'failed') return t('没读出来')
  return s === 'loading' ? '…' : String(n)
}

/** 多收还没退清的订单（S52）；和指标卡共用一次读取 */
function useOverpaid() {
  return useQuery({
    queryKey: ['orders', 'overpaid'], // 退款后随 orders 一起刷新
    queryFn: () => unwrap(api.GET('/api/v1/txn/orders', { params: { query: { overpay_pending: true, limit: 200 } } })),
    refetchInterval: 30_000,
    retry: false
  })
}

/** 已经列为多收待退的订单，不再重复算“作废后到账”异常 */
function openExceptions(list: Schemas['ExceptionOut'][] | undefined, overpaid: Schemas['OrderBrief'][] | undefined) {
  const ids = new Set(overpaid?.map((o) => o.id))
  return (list ?? []).filter((e) => !(e.type === 'PAID_ON_VOID' && ids.has(String(e.detail.order_id))))
}

/** 多收已经退清、异常还没关闭：不写明会被当成还没退（S52）。读取不完整时不下结论 */
function overpayCleared(e: Schemas['ExceptionOut'], over: ReturnType<typeof useOverpaid>) {
  if (e.type !== 'PAID_ON_VOID' || loadState(over) !== 'ok' || !over.data || over.data.length >= 200) return false
  // 两份数据不是同时读的：刚出现的异常，订单列表里可能还没有
  if (over.dataUpdatedAt - Date.parse(e.opened_at) < 60_000) return false
  return !over.data.some((o) => o.id === e.detail.order_id)
}

function KpiRow() {
  const { t } = useT()
  const opt = { refetchInterval: 30_000, retry: false }
  const day = useToday()
  const live = useQuery({ queryKey: ['dat-live'], queryFn: () => unwrap(api.GET('/api/v1/dat/overview/live')), ...opt })
  const floor = useQuery({ queryKey: ['floor'], queryFn: () => unwrap(api.GET('/api/v1/gam/floor')), ...opt })
  const ov = useQuery({ queryKey: ['dat-overview', [day, day], 30], queryFn: () => unwrap(api.GET('/api/v1/dat/overview', { params: { query: { start: day, end: day, idle_days: 30 } } })) })
  const lastWeek = shift(day, -7)
  const prev = useQuery({ queryKey: ['dat-overview', [lastWeek, lastWeek], 30], queryFn: () => unwrap(api.GET('/api/v1/dat/overview', { params: { query: { start: lastWeek, end: lastWeek, idle_days: 30 } } })) })
  const exc = useQuery({ queryKey: ['m01-exc'], queryFn: () => unwrap(api.GET('/api/v1/ops/exceptions', { params: { query: { view: 'open' } } })), ...opt })
  const tk = useQuery({ queryKey: ['m01-tickets'], queryFn: () => unwrap(api.GET('/api/v1/ops/tickets', { params: { query: { view: 'open' } } })), ...opt })
  const arr = useQuery({ queryKey: ['m01-arrivals'], queryFn: () => unwrap(api.GET('/api/v1/rsv/arrivals')), ...opt })

  const rev = ov.data?.current.money.report.revenue_fen
  const before = prev.data?.current.money.report.revenue_fen
  const vs = rev !== undefined && before ? t('比上周同日 {{sign}}{{pct}}%', { sign: rev >= before ? '+' : '−', pct: Math.round((Math.abs(rev - before) / before) * 100) }) : before !== undefined ? t('上周同日没有营收') : prev.error ? t('上周同日的营收没有读出来') : undefined
  // 在店人数按楼层分（顾客首页同一份桌位数据）
  const byFloor = new Map<string, number>()
  const fd = floor.data
  if (fd) {
    const level = new Map<string, string>()
    for (const e of fd.elements as { kind?: string; ref_id?: string | null; floor?: string }[]) if (e.kind === 'TABLE' && e.ref_id) level.set(e.ref_id, e.floor ?? '1F')
    for (const tb of fd.tables) byFloor.set(level.get(tb.id) ?? '1F', (byFloor.get(level.get(tb.id) ?? '1F') ?? 0) + tb.people)
  }
  const checkout = live.data?.tables.filter((tb) => tb.state === 'CHECKOUT').length ?? 0
  const rsv = arr.data?.reservations.length ?? 0
  const party = arr.data?.parties.length ?? 0
  const sExc = loadState(exc)
  const sTk = loadState(tk)
  const over = useOverpaid()
  const sOver = loadState(over)
  const nOver = over.data?.length ?? 0
  const nExc = openExceptions(exc.data, over.data).length
  const nTk = tk.data?.length ?? 0
  const todo = sumKnown([{ state: sExc, n: nExc }, { state: sTk, n: nTk }, { state: sOver, n: nOver }])
  const held = fd?.tables.filter((tb) => tb.status === 'HELD').length ?? 0
  const busy = fd ? fd.total - fd.free - held : 0
  return (
    <div className='m01-kpis'>
      <Kpi label={t('今日营收（经营收入）')} value={rev === undefined ? '—' : yuan(rev)} sub={stateText(loadState(ov)) ?? vs} />
      <Kpi
        label={t('在店人数')}
        value={live.data ? String(live.data.live_billing) : '—'}
        sub={stateText(loadState(live)) ?? (byFloor.size > 1 ? [...byFloor].map(([f, n]) => `${f} ${n}`).join(' · ') : t('计费中的玩家'))}
      />
      <Kpi
        label={t('桌位占用')}
        value={fd ? `${busy} / ${fd.total}` : '—'}
        tone='brand'
        sub={stateText(loadState(floor)) ?? (fd ? `${t('空 {{n}}', { n: fd.free })}${held ? ` · ${t('预留 {{n}}', { n: held })}` : ''}${checkout ? ` · ${t('结账中 {{n}}', { n: checkout })}` : ''}` : undefined)}
      />
      <Kpi label={t('待到店预约 / 拼团')} value={arr.data ? `${rsv} / ${party}` : '—'} sub={stateText(loadState(arr)) ?? (arr.data ? t('今天还没到 {{n}} 组', { n: rsv + party }) : undefined)} />
      <Kpi label={t('待处理')} value={todo === undefined ? '—' : String(todo)} tone={todo ? 'warn' : undefined} sub={`${t('异常 {{exc}} · 工单 {{tk}}', { exc: partText(sExc, nExc), tk: partText(sTk, nTk) })}${sOver === 'denied' ? '' : ` · ${t('多收 {{n}}', { n: partText(sOver, nOver) })}`}${[sExc, sTk, sOver].includes('stale') ? ` · ${t('可能不是最新')}` : ''}`} />
    </div>
  )
}

/** 定稿 M-01「今日营收 · 按小时」：单一序列柱状图，柱顶 4px 圆角，最高一根直接标金额，悬停看每小时 */
function HourlyCard() {
  const { t } = useT()
  const day = useToday()
  const ov = useQuery({ queryKey: ['dat-overview', [day, day], 30], queryFn: () => unwrap(api.GET('/api/v1/dat/overview', { params: { query: { start: day, end: day, idle_days: 30 } } })) })
  const state = loadState(ov)
  const hours = ov.data?.current.money.revenue_hourly ?? []
  // 总营收比各小时加起来多出的部分：会员卡摊销按天计，没有时刻
  const rest = (ov.data?.current.money.report.revenue_fen ?? 0) - hours.reduce((a, h) => a + h.revenue_fen, 0)
  // 只画有营收的时段（前后各留一格），至少 12 格，从营业日开始算起
  const hit = hours.map((h, i) => (h.revenue_fen !== 0 ? i : -1)).filter((i) => i >= 0)
  let from = hit.length ? Math.max(0, hit[0] - 1) : 6
  let to = hit.length ? Math.min(hours.length - 1, hit[hit.length - 1] + 1) : 17
  while (to - from < 11 && (from > 0 || to < hours.length - 1)) {
    if (to < hours.length - 1) to++
    else from--
  }
  const shown = hours.slice(from, to + 1)
  const max = Math.max(1, ...shown.map((h) => h.revenue_fen))
  const top = shown.reduce((m, h) => (h.revenue_fen > m.revenue_fen ? h : m), shown[0] ?? { revenue_fen: 0 })
  const now = fmtTime(Date.now())
  return (
    <div className='m01-panel'>
      <div className='m01-panel__head'>
        <span className='m01-panel__title'>{t('今日营收 · 按小时')}</span>
        <span className='m01-panel__note'>{t('截至 {{now}} · 经营收入，不含充值', { now })}</span>
      </div>
      <div className='m01-bars' role='img' aria-label={t('今日每小时经营收入')}>
        {hit.length === 0 && <span className='m01-bars__empty'>{ov.data ? t('今天还没有按时刻入账的经营收入') : state === 'loading' ? '' : stateText(state)}</span>}
        {shown.map((h) => (
          <div key={h.start_at} className='m01-bars__col' title={`${h.hour}:00 ~ ${h.hour + 1}:00  ${yuan(h.revenue_fen)}`}>
            <div className='m01-bars__plot'>
              {h === top && h.revenue_fen > 0 && <span className='m01-bars__val'>{yuan(h.revenue_fen).replace(/\.00$/, '')}</span>}
              <div className='m01-bars__bar' style={{ height: `${(Math.max(0, h.revenue_fen) / max) * 100}%` }} />
            </div>
            <span className='m01-bars__x'>{h.hour}</span>
          </div>
        ))}
      </div>
      {ov.data && (rest !== 0 || state === 'stale') && (
        <div className='m01-panel__note'>
          {rest !== 0 && t('总营收里另有 {{amount}} 是会员卡摊销，按天计，不分到小时。', { amount: yuan(rest) })}
          {state === 'stale' && ` ${stateText(state)}`}
        </div>
      )}
    </div>
  )
}

const ago = (iso: string) => {
  const m = Math.max(0, Math.round((Date.now() - Date.parse(iso)) / 60000))
  return m < 60 ? t('{{n}} 分钟前', { n: m }) : m < 1440 ? t('{{n}} 小时前', { n: Math.floor(m / 60) }) : t('{{n}} 天前', { n: Math.floor(m / 1440) })
}
const hm = (iso: string) => fmtTime(iso)

/** 实时桌况（S10b；S14e 可切全店 / 各层、立体 / 平面；S14h 起和顾客首页共用 @boardgame/store-map 的定稿画法）：与顾客首页同一个接口，只有桌位状态和在桌桌游。 */
function Seg({ value, options, onChange }: { value: string; options: { value: string; label: string }[]; onChange: (v: string) => void }) {
  return (
    <div className='m01-seg'>
      {options.map((o) => (
        <span key={o.value} className={`m01-seg__item${o.value === value ? ' is-on' : ''}`} onClick={() => onChange(o.value)}>
          {o.label}
        </span>
      ))}
    </div>
  )
}

function FloorCard() {
  const { t } = useT()
  const fq = useQuery({ queryKey: ['floor'], queryFn: () => unwrap(api.GET('/api/v1/gam/floor')), refetchInterval: 30_000 })
  const { data } = fq
  const [level, setLevel] = useState('all')
  const [flat, setFlat] = useState(false)
  if (!data || data.elements.length === 0) {
    return (
      <div className='m01-panel m01-map'>
        <div className='m01-pending__empty'>{data ? t('还没有画门店地图') : stateText(loadState(fq))}</div>
      </div>
    )
  }
  // 单层的店没有"全店"；"全店"总是立体叠放（S14h，同顾客首页）
  const lv = level !== 'all' && data.floors.some((f) => f.code === level) ? level : data.floors.length > 1 ? 'all' : data.floors[0]?.code ?? '1F'
  return (
    <div className='m01-panel m01-map'>
      <div className='m01-panel__head'>
        <span className='m01-panel__title'>
          {t('实时桌况')} <span className='m01-panel__note'>· {stateText(loadState(fq)) ?? t('与顾客首页同一份数据，每 30 秒刷新')}</span>
        </span>
        <span className='m01-panel__tools'>
          {lv !== 'all' && (
            <Seg
              value={flat ? 'flat' : '3d'}
              onChange={(v) => setFlat(v === 'flat')}
              options={[
                { value: '3d', label: t('立体') },
                { value: 'flat', label: t('平面') }
              ]}
            />
          )}
          <Seg
            value={lv}
            onChange={setLevel}
            options={[...(data.floors.length > 1 ? [{ value: 'all', label: t('全店') }] : []), ...data.floors.map((f) => ({ value: f.code, label: f.code }))]}
          />
        </span>
      </div>
      <div className='m01-map__body'>
        <StoreMap3D floor={data} level={lv} tilt={lv === 'all' || !flat} />
      </div>
    </div>
  )
}

interface PendingItem {
  key: string
  kind: 'over' | 'exc' | 'tk' | 'rsv' | 'party'
  title: string
  sub: string
  at: number
  /** 点开的订单 */
  orderId?: string
}
const KIND_TONE: Record<PendingItem['kind'], string> = { over: 'bad', exc: 'bad', tk: 'brand', rsv: 'warn', party: 'ok' }
const KIND_LABEL: Record<PendingItem['kind'], string> = { over: N_('多收待退'), exc: N_('异常'), tk: N_('工单'), rsv: N_('预约'), party: N_('拼团') }

/** 待处理（S14e）：多收待退的订单（S52，点开看订单、退款）、未关闭的异常、未完成的工单、今天待到店的预约和已成团的拼团；没有权限的那类不显示。 */
function PendingCard() {
  const { t } = useT()
  const navigate = useNavigate()
  const opt = { refetchInterval: 30_000, retry: false }
  const exc = useQuery({ queryKey: ['m01-exc'], queryFn: () => unwrap(api.GET('/api/v1/ops/exceptions', { params: { query: { view: 'open' } } })), ...opt })
  const tk = useQuery({ queryKey: ['m01-tickets'], queryFn: () => unwrap(api.GET('/api/v1/ops/tickets', { params: { query: { view: 'open' } } })), ...opt })
  const arr = useQuery({ queryKey: ['m01-arrivals'], queryFn: () => unwrap(api.GET('/api/v1/rsv/arrivals')), ...opt })
  const over = useOverpaid()
  const [openId, setOpenId] = useState<string>()
  const states = [over, exc, tk, arr].map(loadState)
  const missing = [t('多收的订单'), t('异常'), t('工单'), t('预约和拼团')].filter((_, i) => states[i] === 'failed')
  const items: PendingItem[] = [
    ...(over.data ?? []).map((o) => ({
      key: `o${o.id}`,
      kind: 'over' as const,
      title: `${o.code} · ${yuan(o.overpayment_pending_fen)}`,
      sub: `${dictLabel('txn.order_source', o.source_type)} · ${t('查看订单')} ›`,
      at: Date.parse(o.created_at),
      orderId: o.id
    })),
    ...openExceptions(exc.data, over.data).map((e) => ({
      key: `e${e.id}`,
      kind: 'exc' as const,
      title: `${dictLabel('ops.exception_type', e.type)}${e.table_code ? ` · ${e.table_code}` : ''}`,
      sub: overpayCleared(e, over) ? t('多收已退清，请关闭这条异常') : `${e.amount_fen ? `${yuan(e.amount_fen)} · ` : ''}${ago(e.opened_at)}`,
      at: Date.parse(e.opened_at)
    })),
    ...(tk.data ?? []).map((k) => ({
      key: `t${k.id}`,
      kind: 'tk' as const,
      title: `${k.table_code ? `${k.table_code} ` : ''}${dictLabel('ops.ticket_type', k.type)}${k.copy_label ? ` · ${k.copy_label}` : ''}`,
      sub: `${ago(k.created_at)} · ${k.assignee_name ? t('{{name}} 处理中', { name: k.assignee_name }) : t('待领取')}`,
      at: Date.parse(k.created_at)
    })),
    ...(arr.data?.reservations ?? []).map((r) => ({
      key: `r${r.id}`,
      kind: 'rsv' as const,
      title: `${t('{{time}} · {{count}} 人', { time: hm(r.start_at), count: r.party_size })}${r.held_table_code ? ` · ${r.held_table_code}` : ''}`,
      sub: r.note ?? t('待到店'),
      at: Date.parse(r.start_at)
    })),
    ...(arr.data?.parties ?? []).map((p) => ({
      key: `p${p.id}`,
      kind: 'party' as const,
      title: t('{{time}} · {{name}} · {{count}} 人', { time: hm(p.start_at), name: p.title?.name ?? t('开放局'), count: p.member_count }),
      sub: t('已成团，待到店'),
      at: Date.parse(p.start_at)
    }))
  ]
  const order: PendingItem['kind'][] = ['over', 'exc', 'tk', 'rsv', 'party']
  items.sort((a, b) => order.indexOf(a.kind) - order.indexOf(b.kind) || a.at - b.at)
  return (
    <div className='m01-panel m01-pending'>
      <div className='m01-panel__head'>
        <span className='m01-panel__title'>{t('待处理')}</span>
        <span className='m01-panel__link' role='link' onClick={() => navigate('/floor')}>
          {t('去现场管理')} ›
        </span>
      </div>
      {missing.length > 0 && (
        <div className='m01-pending__empty'>{t('{{kinds}}没有读出来，这里不全', { kinds: missing.join(t('、')) })}</div>
      )}
      {items.length === 0 && !missing.length && states.every((s) => s !== 'loading') && (
        <div className='m01-pending__empty'>{states.every((s) => s === 'denied') ? t('没有权限查看') : t('暂无待处理事项')}</div>
      )}
      <div className='m01-pending__list'>
        {items.slice(0, 20).map((i) => (
          <div
            key={i.key}
            className={`m01-pending__row${i.orderId ? ' m01-pending__row--link' : ''}`}
            {...(i.orderId && { role: 'button', tabIndex: 0, onClick: () => setOpenId(i.orderId), onKeyDown: (e: KeyboardEvent) => e.key === 'Enter' && setOpenId(i.orderId) })}
          >
            <span className={`m01-pill m01-pill--${KIND_TONE[i.kind]}`}>{t(KIND_LABEL[i.kind])}</span>
            <span className='m01-pending__title'>{i.title}</span>
            <span className='m01-pending__sub'>{i.sub}</span>
          </div>
        ))}
        {items.length > 20 && <div className='m01-pending__empty'>{t('还有 {{n}} 项没有显示', { n: items.length - 20 })}</div>}
      </div>
      <OrderDrawer orderId={openId} onClose={() => setOpenId(undefined)} />
    </div>
  )
}

function Section({ title, children }: { title: string; children: ReactNode }) {
  return (
    <Card title={title} size='small' bordered>
      <Space breakLine>{children}</Space>
    </Card>
  )
}

function Periods({ cur, prev, defs }: { cur: Period; prev: Period; defs: Map<string, Def> }) {
  const { t } = useT()
  const m = cur.money
  const pm = prev.money
  const collected = (p: Period) => Object.values(p.money.report.collected ?? {}).reduce((a, b) => a + b, 0)
  const tr = cur.traffic
  const pt = prev.traffic
  const g = cur.games
  const q = cur.quality
  const single = cur.start === cur.end
  const points = single
    ? (tr.curve ?? []).map((p) => ({
        label: fmtTime(p.at),
        value: p.value
      }))
    : tr.daily_visits.map((d) => ({ label: fmtMonthDay(d.day), value: d.count }))
  return (
    <>
      <Section title={t('营收与收款')}>
        <Tile code='revenue' defs={defs} value={yuan(m.report.revenue_fen)} cur={m.report.revenue_fen} prev={pm.report.revenue_fen} />
        <Tile code='collected' defs={defs} value={yuan(collected(cur))} cur={collected(cur)} prev={collected(prev)} />
        <Tile code='topup' defs={defs} value={yuan(m.topup)} cur={m.topup} prev={pm.topup} />
        <Tile code='membership_sales' defs={defs} value={yuan(m.report.membership_sales_fen)} cur={m.report.membership_sales_fen} prev={pm.report.membership_sales_fen} />
        <Tile code='discounts' defs={defs} value={yuan(m.discounts)} cur={m.discounts} prev={pm.discounts} />
        <Tile code='refunds' defs={defs} value={yuan(m.report.refund_fen)} cur={m.report.refund_fen} prev={pm.report.refund_fen} />
        <Tile code='debt_new' defs={defs} value={yuan(m.report.debt_new_fen)} cur={m.report.debt_new_fen} prev={pm.report.debt_new_fen} />
        <Tile code='debt_outstanding' defs={defs} value={yuan(m.debt_outstanding)} note={t('当前')} />
        <Tile code='wallet_balance' defs={defs} value={yuan(m.wallet_balance)} note={t('当前')} />
      </Section>
      <Section title={t('客流与桌位')}>
        <Tile code='visits' defs={defs} value={String(tr.visits)} cur={tr.visits} prev={pt.visits} />
        <Tile code='customers' defs={defs} value={String(tr.customers)} cur={tr.customers} prev={pt.customers} />
        <Tile code='new_customers' defs={defs} value={String(tr.new_customers)} cur={tr.new_customers} prev={pt.new_customers} />
        <Tile code='bind_rate' defs={defs} value={pct(tr.bind_rate)} cur={tr.bind_rate} prev={pt.bind_rate} />
        <Tile code='member_share' defs={defs} value={pct(tr.member_share)} cur={tr.member_share} prev={pt.member_share} />
        <Tile code='stay_avg_minutes' defs={defs} value={num(tr.stay_avg_minutes, (s) => t('{{v}} 分', { v: s }))} cur={tr.stay_avg_minutes} prev={pt.stay_avg_minutes} />
        <Tile code='stay_median_minutes' defs={defs} value={num(tr.stay_median_minutes, (s) => t('{{v}} 分', { v: s }))} cur={tr.stay_median_minutes} prev={pt.stay_median_minutes} />
        <Tile code='table_util' defs={defs} value={pct(tr.table_util)} cur={tr.table_util} prev={pt.table_util} />
        <Tile code='seat_util' defs={defs} value={pct(tr.seat_util)} cur={tr.seat_util} prev={pt.seat_util} />
        <Tile code='avg_concurrent' defs={defs} value={num(tr.avg_concurrent)} cur={tr.avg_concurrent} prev={pt.avg_concurrent} />
        <Tile code='open_hours' defs={defs} value={num(tr.open_hours, (s) => t('{{v}} 小时', { v: s }))} cur={tr.open_hours} prev={pt.open_hours} />
      </Section>
      <Card title={single ? t('在店人数（每 15 分钟）') : t('每日人次')} size='small' bordered>
        <MiniChart kind={single ? 'line' : 'bar'} points={points} unit={t('人')} />
      </Card>
      <Section title={t('桌游')}>
        <Tile code='placements' defs={defs} value={String(g.placements)} cur={g.placements} prev={prev.games.placements} />
        <Tile code='turnover' defs={defs} value={num(g.turnover)} cur={g.turnover} prev={prev.games.turnover} note={t('可用库存 {{count}} 盒', { count: g.available_copies })} />
        <Tile code='reshelve_avg_minutes' defs={defs} value={num(g.reshelve_avg_minutes, (s) => t('{{v}} 分', { v: s }))} cur={g.reshelve_avg_minutes} prev={prev.games.reshelve_avg_minutes} />
        <Tile code='idle_copies' defs={defs} value={String(g.idle_count)} note={t('近 {{days}} 天没上桌', { days: g.idle_days })} />
      </Section>
      <Space style={{ width: '100%' }} align='start' breakLine>
        <Card title={t('热门桌游前 10')} size='small' bordered style={{ minWidth: 360 }}>
          <Table
            rowKey='title_id'
            size='small'
            data={g.top_titles}
            columns={[
              { colKey: 'name', title: t('作品'), cell: ({ row }) => tt(row.name) },
              { colKey: 'placements', title: t('在桌次数'), width: 90 },
              { colKey: 'hours', title: t('在桌小时'), width: 90 }
            ]}
          />
        </Card>
        <Card title={t('未上桌桌游（近 {{days}} 天，共 {{count}} 盒，显示前 50）', { days: g.idle_days, count: g.idle_count })} size='small' bordered style={{ minWidth: 420 }}>
          <Table
            rowKey='copy_id'
            size='small'
            maxHeight={320}
            data={g.idle_copies}
            columns={[
              { colKey: 'code', title: t('编号'), width: 150 },
              { colKey: 'title_name', title: t('作品') },
              {
                colKey: 'last_placed_at',
                title: t('上次在桌'),
                width: 110,
                cell: ({ row }) => (row.last_placed_at ? row.last_placed_at.slice(0, 10) : t('从未'))
              }
            ]}
          />
        </Card>
      </Space>
      <Typography.Text theme='secondary'>
        {t('数据质量：{{a}} {{av}} · {{b}} {{bv}} 人（时长按现在计，数字会变） · {{c}} {{cv}}（{{sessions}} 个桌位会话） · 对比上期 {{from}} ~ {{to}}', {
          a: tt(defs.get('correction_rate')?.name) || t('修正率'),
          av: pct(q.correction_rate),
          b: tt(defs.get('provisional_seats')?.name) || t('计时未结束'),
          bv: q.provisional_seats,
          c: tt(defs.get('placement_coverage')?.name) || t('在桌记录覆盖率'),
          cv: pct(q.placement_coverage),
          sessions: q.table_sessions,
          from: prev.start,
          to: prev.end
        })}
      </Typography.Text>
    </>
  )
}

/** M-01 店铺状况（DAT-07，S9a spec §4）：数字全部由后端按指标字典口径计算，前端只展示和算变化百分比。 */
export function OverviewPage() {
  const { t } = useT()
  const navigate = useNavigate()
  const maxDays = useReportMaxDays()
  const [picked, setRange, setRecent] = useRecentDays(1)
  const range = clampRange(picked, maxDays).range
  const [idle, setIdle] = useState(30)
  const { data: defList } = useQuery({ queryKey: ['dat-metrics'], queryFn: () => unwrap(api.GET('/api/v1/dat/metrics')) })
  const defs = useMemo(() => new Map((defList ?? []).filter((d) => d.current).map((d) => [d.code, d])), [defList])
  const { data, error, isFetching, refetch } = useQuery({
    queryKey: ['dat-overview', range, idle],
    queryFn: () => unwrap(api.GET('/api/v1/dat/overview', { params: { query: { start: range[0], end: range[1], idle_days: idle } } }))
  })
  return (
    <Card
      title={t('店铺状况')}
      actions={
        <Space size={8}>
          <Button variant='outline' onClick={() => document.getElementById('m01-report')?.scrollIntoView({ behavior: 'smooth' })}>
            {t('营业日报')}
          </Button>
          <Button variant='outline' onClick={() => navigate('/system')}>
            {t('导出')}
          </Button>
        </Space>
      }
    >
      <div className='m01'>
        <KpiRow />
        <div className='m01-grid'>
          <FloorCard />
          <div className='m01-side'>
            <HourlyCard />
            <PendingCard />
          </div>
        </div>
        <div id='m01-report' className='m01-report__head'>
          <span className='m01-panel__title'>{t('营业日报与经营分析')}</span>
          <Space align='center' breakLine>
            <LimitedRangePicker value={range} onChange={setRange} maxDays={maxDays} />
            <Button variant='text' onClick={() => setRecent(1)}>
              {t('今天')}
            </Button>
            <Button variant='text' onClick={() => setRecent(1, 1)}>
              {t('昨天')}
            </Button>
            <Button variant='text' onClick={() => setRecent(7)}>
              {t('近 7 天')}
            </Button>
            <Button variant='text' onClick={() => setRecent(30)}>
              {t('近 30 天')}
            </Button>
            <Select
              style={{ width: 160 }}
              value={idle}
              onChange={(v) => setIdle(Number(v))}
              options={[7, 30, 90].map((d) => ({ label: t('未上桌按近 {{d}} 天', { d }), value: d }))}
            />
            <Button variant='outline' loading={isFetching} onClick={() => refetch()}>
              {t('刷新')}
            </Button>
            {error && <Typography.Text theme='error'>{errorText(error)}</Typography.Text>}
          </Space>
        </div>
        {data && (
          <Space direction='vertical' style={{ width: '100%' }}>
            <Periods cur={data.current} prev={data.previous} defs={defs} />
          </Space>
        )}
      </div>
    </Card>
  )
}
