import { useQuery } from '@tanstack/react-query'
import { useMemo, useState, type ReactNode } from 'react'
import { Button, Card, DateRangePicker, Select, Space, Table, Tag, Tooltip, Typography } from 'tdesign-react'
import { api, unwrap, type Schemas } from '../../api'
import { yuan } from '../../money'
import { shift, today } from '../ops/dates'
import { FloorMap } from '../../components/FloorMap'
import { MiniChart } from './Chart'

type Period = Schemas['Period']
type Def = Schemas['MetricDef']

const STATE: Record<string, { text: string; theme: 'default' | 'primary' | 'warning' | 'danger' }> = {
  FREE: { text: '空闲', theme: 'default' },
  BUSY: { text: '使用中', theme: 'primary' },
  CHECKOUT: { text: '结账中', theme: 'warning' },
  MAINTENANCE: { text: '维修', theme: 'danger' }
}

const pct = (v: number | null | undefined) => (v === null || v === undefined ? '—' : `${(v * 100).toFixed(1)}%`)
const num = (v: number | null | undefined, unit = '') =>
  v === null || v === undefined ? '—' : `${Number.isInteger(v) ? v : v.toFixed(v >= 10 ? 1 : 2)}${unit}`

/** 本期相对上期的变化（上期为 0 或缺失时不显示） */
function change(cur: number | null | undefined, prev: number | null | undefined): ReactNode {
  if (cur === null || cur === undefined || !prev) return null
  const d = (cur - prev) / Math.abs(prev)
  if (Math.abs(d) < 0.0005) return <Typography.Text theme='secondary'>持平</Typography.Text>
  return <Typography.Text theme='secondary'>{`${d > 0 ? '↑' : '↓'} ${(Math.abs(d) * 100).toFixed(1)}%`}</Typography.Text>
}

function Tile({ code, defs, value, cur, prev, note }: { code: string; defs: Map<string, Def>; value: string; cur?: number | null; prev?: number | null; note?: string }) {
  const def = defs.get(code)
  return (
    <div style={{ minWidth: 132, padding: '8px 12px', border: '1px solid var(--td-component-stroke)', borderRadius: 6 }}>
      <Tooltip content={def ? `${def.definition}（v${def.version}）` : code}>
        <Typography.Text theme='secondary' style={{ cursor: 'help', borderBottom: '1px dashed var(--td-component-stroke)' }}>
          {def?.name ?? code}
        </Typography.Text>
      </Tooltip>
      <div style={{ fontSize: 20, fontWeight: 600, margin: '4px 0' }}>{value}</div>
      <div style={{ minHeight: 20 }}>{note ? <Typography.Text theme='secondary'>{note}</Typography.Text> : change(cur, prev)}</div>
    </div>
  )
}

function Live({ defs }: { defs: Map<string, Def> }) {
  const { data } = useQuery({
    queryKey: ['dat-live'],
    queryFn: () => unwrap(api.GET('/api/v1/dat/overview/live')),
    refetchInterval: 30_000
  })
  if (!data) return null
  return (
    <Card title='实时' size='small' bordered>
      <Space direction='vertical' style={{ width: '100%' }}>
        <Space breakLine>
          <Tile code='live_billing' defs={defs} value={String(data.live_billing)} />
          <Tile code='live_tickets' defs={defs} value={String(data.live_tickets)} note={`待领取 ${data.tickets_open} · 处理中 ${data.tickets_in_progress}`} />
          <Tile code='live_exceptions' defs={defs} value={String(data.live_exceptions)} />
          <Tile code='live_reshelve' defs={defs} value={String(data.live_reshelve)} />
        </Space>
        <Space breakLine>
          {data.tables.map((t) => (
            <Tag key={t.table_id} theme={STATE[t.state].theme} variant='light-outline'>
              {t.code} · {STATE[t.state].text}
              {t.players ? ` · ${t.players}/${t.capacity} 人` : ''}
            </Tag>
          ))}
        </Space>
      </Space>
    </Card>
  )
}

/** 门店地图（S10b）：与顾客首页同一个接口，只有桌位状态和在桌桌游。 */
function FloorCard() {
  const { data } = useQuery({ queryKey: ['floor'], queryFn: () => unwrap(api.GET('/api/v1/gam/floor')), refetchInterval: 30_000 })
  if (!data || data.elements.length === 0) return null
  return (
    <Card title={`门店地图 · 空桌 ${data.free} / ${data.total}`} size='small' bordered>
      <div style={{ overflowX: 'auto' }}>
        <FloorMap floor={data} />
      </div>
    </Card>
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
        label: new Date(p.at).toLocaleTimeString('zh-CN', { timeZone: 'Asia/Shanghai', hour: '2-digit', minute: '2-digit' }),
        value: p.value
      }))
    : tr.daily_visits.map((d) => ({ label: d.day.slice(5), value: d.count }))
  return (
    <>
      <Section title='营收与收款'>
        <Tile code='revenue' defs={defs} value={yuan(m.report.revenue_fen)} cur={m.report.revenue_fen} prev={pm.report.revenue_fen} />
        <Tile code='collected' defs={defs} value={yuan(collected(cur))} cur={collected(cur)} prev={collected(prev)} />
        <Tile code='topup' defs={defs} value={yuan(m.topup)} cur={m.topup} prev={pm.topup} />
        <Tile code='membership_sales' defs={defs} value={yuan(m.report.membership_sales_fen)} cur={m.report.membership_sales_fen} prev={pm.report.membership_sales_fen} />
        <Tile code='discounts' defs={defs} value={yuan(m.discounts)} cur={m.discounts} prev={pm.discounts} />
        <Tile code='refunds' defs={defs} value={yuan(m.report.refund_fen)} cur={m.report.refund_fen} prev={pm.report.refund_fen} />
        <Tile code='debt_new' defs={defs} value={yuan(m.report.debt_new_fen)} cur={m.report.debt_new_fen} prev={pm.report.debt_new_fen} />
        <Tile code='debt_outstanding' defs={defs} value={yuan(m.debt_outstanding)} note='当前' />
        <Tile code='wallet_balance' defs={defs} value={yuan(m.wallet_balance)} note='当前' />
      </Section>
      <Section title='客流与桌位'>
        <Tile code='visits' defs={defs} value={String(tr.visits)} cur={tr.visits} prev={pt.visits} />
        <Tile code='customers' defs={defs} value={String(tr.customers)} cur={tr.customers} prev={pt.customers} />
        <Tile code='new_customers' defs={defs} value={String(tr.new_customers)} cur={tr.new_customers} prev={pt.new_customers} />
        <Tile code='bind_rate' defs={defs} value={pct(tr.bind_rate)} cur={tr.bind_rate} prev={pt.bind_rate} />
        <Tile code='member_share' defs={defs} value={pct(tr.member_share)} cur={tr.member_share} prev={pt.member_share} />
        <Tile code='stay_avg_minutes' defs={defs} value={num(tr.stay_avg_minutes, ' 分')} cur={tr.stay_avg_minutes} prev={pt.stay_avg_minutes} />
        <Tile code='stay_median_minutes' defs={defs} value={num(tr.stay_median_minutes, ' 分')} cur={tr.stay_median_minutes} prev={pt.stay_median_minutes} />
        <Tile code='table_util' defs={defs} value={pct(tr.table_util)} cur={tr.table_util} prev={pt.table_util} />
        <Tile code='seat_util' defs={defs} value={pct(tr.seat_util)} cur={tr.seat_util} prev={pt.seat_util} />
        <Tile code='avg_concurrent' defs={defs} value={num(tr.avg_concurrent)} cur={tr.avg_concurrent} prev={pt.avg_concurrent} />
        <Tile code='open_hours' defs={defs} value={num(tr.open_hours, ' 小时')} cur={tr.open_hours} prev={pt.open_hours} />
      </Section>
      <Card title={single ? '在店人数（每 15 分钟）' : '每日人次'} size='small' bordered>
        <MiniChart kind={single ? 'line' : 'bar'} points={points} unit='人' />
      </Card>
      <Section title='桌游'>
        <Tile code='placements' defs={defs} value={String(g.placements)} cur={g.placements} prev={prev.games.placements} />
        <Tile code='turnover' defs={defs} value={num(g.turnover)} cur={g.turnover} prev={prev.games.turnover} note={`可用库存 ${g.available_copies} 盒`} />
        <Tile code='reshelve_avg_minutes' defs={defs} value={num(g.reshelve_avg_minutes, ' 分')} cur={g.reshelve_avg_minutes} prev={prev.games.reshelve_avg_minutes} />
        <Tile code='idle_copies' defs={defs} value={String(g.idle_count)} note={`近 ${g.idle_days} 天没上桌`} />
      </Section>
      <Space style={{ width: '100%' }} align='start' breakLine>
        <Card title='热门桌游前 10' size='small' bordered style={{ minWidth: 360 }}>
          <Table
            rowKey='title_id'
            size='small'
            data={g.top_titles}
            columns={[
              { colKey: 'name', title: '作品' },
              { colKey: 'placements', title: '在桌次数', width: 90 },
              { colKey: 'hours', title: '在桌小时', width: 90 }
            ]}
          />
        </Card>
        <Card title={`未上桌桌游（近 ${g.idle_days} 天，共 ${g.idle_count} 盒，显示前 50）`} size='small' bordered style={{ minWidth: 420 }}>
          <Table
            rowKey='copy_id'
            size='small'
            maxHeight={320}
            data={g.idle_copies}
            columns={[
              { colKey: 'code', title: '编号', width: 150 },
              { colKey: 'title_name', title: '作品' },
              {
                colKey: 'last_placed_at',
                title: '上次在桌',
                width: 110,
                cell: ({ row }) => (row.last_placed_at ? row.last_placed_at.slice(0, 10) : '从未')
              }
            ]}
          />
        </Card>
      </Space>
      <Typography.Text theme='secondary'>
        数据质量：{defs.get('correction_rate')?.name ?? '修正率'} {pct(q.correction_rate)} · {defs.get('provisional_seats')?.name ?? '计时未结束'} {q.provisional_seats} 人（时长按现在计，数字会变） ·{' '}
        {defs.get('placement_coverage')?.name ?? '在桌记录覆盖率'} {pct(q.placement_coverage)}（{q.table_sessions} 个桌位会话） · 对比上期 {prev.start} ~ {prev.end}
      </Typography.Text>
    </>
  )
}

/** M-01 店铺状况（DAT-07，S9a spec §4）：数字全部由后端按指标字典口径计算，前端只展示和算变化百分比。 */
export function OverviewPage() {
  const [range, setRange] = useState<[string, string]>(() => [today(), today()])
  const [idle, setIdle] = useState(30)
  const { data: defList } = useQuery({ queryKey: ['dat-metrics'], queryFn: () => unwrap(api.GET('/api/v1/dat/metrics')) })
  const defs = useMemo(() => new Map((defList ?? []).filter((d) => d.current).map((d) => [d.code, d])), [defList])
  const { data, error, isFetching, refetch } = useQuery({
    queryKey: ['dat-overview', range, idle],
    queryFn: () => unwrap(api.GET('/api/v1/dat/overview', { params: { query: { start: range[0], end: range[1], idle_days: idle } } }))
  })
  const quick = (days: number, offset = 0) => setRange([shift(today(), -days + 1 - offset), shift(today(), -offset)])
  return (
    <Card title='M-01 店铺状况'>
      <Space direction='vertical' style={{ width: '100%' }}>
        <Live defs={defs} />
        <FloorCard />
        <Space align='center' breakLine>
          <DateRangePicker value={range} onChange={(v) => v.length === 2 && setRange([String(v[0]), String(v[1])])} />
          <Button variant='text' onClick={() => quick(1)}>
            今天
          </Button>
          <Button variant='text' onClick={() => quick(1, 1)}>
            昨天
          </Button>
          <Button variant='text' onClick={() => quick(7)}>
            近 7 天
          </Button>
          <Button variant='text' onClick={() => quick(30)}>
            近 30 天
          </Button>
          <Select
            style={{ width: 160 }}
            value={idle}
            onChange={(v) => setIdle(Number(v))}
            options={[7, 30, 90].map((d) => ({ label: `未上桌按近 ${d} 天`, value: d }))}
          />
          <Button variant='outline' loading={isFetching} onClick={() => refetch()}>
            刷新
          </Button>
          {error && <Typography.Text theme='error'>{(error as Error).message}</Typography.Text>}
        </Space>
        {data && <Periods cur={data.current} prev={data.previous} defs={defs} />}
      </Space>
    </Card>
  )
}
