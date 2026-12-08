import { useQuery } from '@tanstack/react-query'
import { useState } from 'react'
import { Button, Dialog, InputNumber, Space, Table, Typography } from 'tdesign-react'
import { api, unwrap, type Schemas } from '../../api'
import { Empty, Pill, Section } from '../../components/Detail'
import '../../components/detail.css'
import { yuan } from '../../money'
import { useSession } from '../../session'
import { fmtTime, useWrite } from '../common'
import { CHANNEL } from '../games/Purchase'
import './payback.css'

type Title = Schemas['PaybackTitle']
type Item = Schemas['PaybackCopy']
type Settings = Schemas['PurchaseAdviceSettings']

const pct = (v: number | null | undefined) => (v === null || v === undefined ? '—' : `${Math.round(v * 100)}%`)
const day = (iso: string | null | undefined) => (iso ? fmtTime(iso).slice(0, 10) : '从未')

function PaybackPill({ v }: { v: number | null | undefined }) {
  if (v === null || v === undefined) return <Pill>未知</Pill>
  return <Pill tone={v >= 1 ? 'green' : v >= 0.5 ? 'blue' : 'orange'}>{pct(v)}</Pill>
}

/** 桌游回本与采购建议（S17，DAT-12）：开业累计；桌费按在桌时长分摊，租金直接归属。 */
export function PaybackPage() {
  const { data: rep } = useQuery({ queryKey: ['dat-payback'], queryFn: () => unwrap(api.GET('/api/v1/dat/payback')) })
  const { data: adv } = useQuery({ queryKey: ['dat-advice'], queryFn: () => unwrap(api.GET('/api/v1/dat/purchase-advice')) })
  const { can } = useSession()
  const [editing, setEditing] = useState(false)

  return (
    <div className='payback'>
      {rep && (
        <section className='detail-card payback-sum'>
          {[
            ['已知采购成本', yuan(rep.total_cost_fen)],
            ['桌游分到的收入', yuan(rep.total_income_fen)],
            ['整体回本', pct(rep.total_cost_fen ? rep.titles.reduce((n, t) => n + t.priced_income_fen, 0) / rep.total_cost_fen : null)],
            ['未归属桌费', yuan(rep.unattributed_fee_fen)],
            ['未填采购价', `${rep.unpriced_copies} 盒`]
          ].map(([k, v]) => (
            <div key={k} className='detail-stat'>
              <div className='detail-stat__value'>{v}</div>
              <div className='detail-stat__label'>{k}</div>
            </div>
          ))}
        </section>
      )}

      {adv && (
        <>
          <div className='payback-advice-head'>
            <h3>采购建议</h3>
            <Typography.Text theme='secondary'>
              统计 {adv.window_first} ~ {adv.window_last}（近 {adv.settings.window_days} 天）
            </Typography.Text>
            {can('plt.config.manage') && (
              <Button variant='text' onClick={() => setEditing(true)}>
                阈值设置
              </Button>
            )}
          </div>
          <div className='payback-advice'>
            <Section title={<>热门补货 <Pill tone='blue'>{adv.restock.length}</Pill></>} flush>
              {adv.restock.length ? (
                <ul className='payback-list'>
                  {adv.restock.map((r) => (
                    <li key={r.title_id}>
                      <b>{r.name}</b>
                      <span>
                        {r.copies} 盒 · 每盒 {r.plays_per_copy} 次 · 没空闲 {r.unmet} 次{r.wishes ? ` · ${r.wishes} 人想玩` : ''}
                      </span>
                    </li>
                  ))}
                </ul>
              ) : (
                <Empty>暂时没有供不应求的作品</Empty>
              )}
            </Section>
            <Section title={<>新购 <Pill tone='violet'>{adv.buy.length}</Pill></>} flush>
              {adv.buy.length ? (
                <ul className='payback-list'>
                  {adv.buy.map((b) => (
                    <li key={b.title_id}>
                      <b>{b.name}</b>
                      <span>
                        {b.wishes} 人想玩 · 没空闲 {b.unmet} 次
                      </span>
                    </li>
                  ))}
                </ul>
              ) : (
                <Empty>暂时没有呼声高、店里又没有的作品</Empty>
              )}
            </Section>
            <Section title={<>闲置处理 <Pill tone='orange'>{adv.idle.length}</Pill></>} flush>
              {adv.idle.length ? (
                <ul className='payback-list'>
                  {adv.idle.map((i) => (
                    <li key={i.copy_id}>
                      <b>
                        {i.name} <small>{i.code}</small>
                      </b>
                      <span>
                        {yuan(i.purchase_price_fen)} · 最近上桌 {day(i.last_played_at)} · {i.suggestion}
                      </span>
                    </li>
                  ))}
                </ul>
              ) : (
                <Empty>没有长期闲置的库存</Empty>
              )}
            </Section>
          </div>
        </>
      )}

      <Table
        rowKey='title_id'
        size='small'
        data={rep?.titles ?? []}
        loading={!rep}
        pagination={{ defaultPageSize: 20, total: rep?.titles.length ?? 0 }}
        expandedRow={({ row }: { row: Title }) => <Items items={row.items} />}
        expandOnRowClick
        columns={[
          { colKey: 'name', title: '作品', ellipsis: true },
          {
            colKey: 'copies',
            title: '盒数',
            width: 130,
            cell: ({ row }: { row: Title }) => (row.priced_copies < row.copies ? `${row.copies}（已填价 ${row.priced_copies}）` : row.copies)
          },
          { colKey: 'cost_fen', title: '采购成本', width: 110, cell: ({ row }: { row: Title }) => (row.priced_copies ? yuan(row.cost_fen) : '未知') },
          { colKey: 'plays', title: '游玩次数', width: 90 },
          { colKey: 'income_fen', title: '分到的收入', width: 110, cell: ({ row }: { row: Title }) => yuan(row.income_fen) },
          { colKey: 'payback', title: '回本进度', width: 100, cell: ({ row }: { row: Title }) => <PaybackPill v={row.payback} /> },
          { colKey: 'cost_per_play_fen', title: '每次游玩成本', width: 120, cell: ({ row }: { row: Title }) => yuan(row.cost_per_play_fen) },
          { colKey: 'last_played_at', title: '最近上桌', width: 110, cell: ({ row }: { row: Title }) => day(row.last_played_at) }
        ]}
      />
      <Typography.Text theme='secondary'>
        口径：已付清的桌费（按标价，不扣优惠）平均到玩家计时的每一分钟，分给当时在这张桌上的桌游，同时有几盒就平分；桌上没有桌游的时段不归属。租金、逾期费、赔偿直接归给被租的那盒。采购价未知的不计入回本进度。
      </Typography.Text>
      {editing && adv && <SettingsDialog initial={adv.settings} onClose={() => setEditing(false)} />}
    </div>
  )
}

function Items({ items }: { items: Item[] }) {
  return (
    <Table
      rowKey='copy_id'
      size='small'
      data={items}
      columns={[
        { colKey: 'code', title: '库存', width: 200 },
        { colKey: 'purchase_price_fen', title: '采购价', width: 100, cell: ({ row }: { row: Item }) => (row.purchase_price_fen === null ? '未知' : yuan(row.purchase_price_fen)) },
        {
          colKey: 'purchased_on',
          title: '采购',
          width: 150,
          cell: ({ row }: { row: Item }) => [row.purchased_on, row.purchase_channel && CHANNEL[row.purchase_channel as keyof typeof CHANNEL]].filter(Boolean).join(' · ') || '—'
        },
        { colKey: 'plays', title: '游玩', width: 70 },
        { colKey: 'table_fee_fen', title: '桌费分摊', width: 100, cell: ({ row }: { row: Item }) => yuan(row.table_fee_fen) },
        { colKey: 'rental_fen', title: '租金', width: 90, cell: ({ row }: { row: Item }) => yuan(row.rental_fen) },
        { colKey: 'payback', title: '回本', width: 90, cell: ({ row }: { row: Item }) => <PaybackPill v={row.payback} /> },
        { colKey: 'cost_per_play_fen', title: '每次成本', width: 100, cell: ({ row }: { row: Item }) => yuan(row.cost_per_play_fen) }
      ]}
    />
  )
}

const FIELDS: [keyof Settings, string, string][] = [
  ['window_days', '统计窗口', '天'],
  ['hot_plays_per_copy', '热门：每盒游玩达到', '次'],
  ['hot_unmet', '热门：或没空闲达到', '次'],
  ['buy_min_demand', '新购：想玩 + 没空闲至少', '次'],
  ['idle_days', '闲置：多少天没上桌也没租出', '天']
]

function SettingsDialog({ initial, onClose }: { initial: Settings; onClose: () => void }) {
  const [f, setF] = useState<Settings>(initial)
  const save = useWrite((body: Settings) => unwrap(api.PUT('/api/v1/dat/purchase-advice/settings', { body })), [['dat-advice']])
  return (
    <Dialog visible header='采购建议阈值' onClose={onClose} confirmBtn={{ content: '保存', loading: save.isPending }} onConfirm={() => save.mutate(f, { onSuccess: onClose })}>
      <Space direction='vertical' style={{ width: '100%' }}>
        {FIELDS.map(([k, label, unit]) => (
          <InputNumber key={k} label={`${label}：`} suffix={unit} min={1} max={k.endsWith('days') ? 730 : 1000} theme='normal' value={f[k]} onChange={(v) => setF({ ...f, [k]: Number(v) || initial[k] })} />
        ))}
      </Space>
    </Dialog>
  )
}
