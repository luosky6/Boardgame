import { useQuery } from '@tanstack/react-query'
import { useState } from 'react'
import { Card, Descriptions, Space, Table, Typography } from 'tdesign-react'
import { api, unwrap, type Schemas } from '../../api'
import { t, useT } from '../../i18n'
import { shift, today } from '../ops/dates'
import { LimitedRangePicker } from '../../components/LimitedRangePicker'
import { useReportMaxDays } from '../../limits'
import { TICKET_TYPE } from '../ops/Work'
import { EXCEPTION_TYPE, UNMET_KIND } from '@boardgame/labels'

type Ratio = Schemas['Ratio']

const UNMET = UNMET_KIND

/** 比率：分母为 0 时显示"—"，并给出分子 / 分母 */
const pct = (r: Ratio) => (r.value == null ? '—' : `${(r.value * 100).toFixed(1)}%（${r.numerator}/${r.denominator}）`)
const mins = (v: number | null | undefined, n: number) => (v == null ? '—' : t('{{v}} 分钟（{{n}} 单）', { v: v.toFixed(1), n }))

/** 运营报表（DAT-08，S13a spec §3）：工单、异常、预约、拼团、未满足需求、租借；口径见指标字典。 */
export function OpsReport() {
  const { t } = useT()
  const maxDays = useReportMaxDays()
  const [range, setRange] = useState<[string, string]>(() => [shift(today(), -6), today()])
  const { data, error } = useQuery({
    queryKey: ['dat-ops-report', range],
    queryFn: () => unwrap(api.GET('/api/v1/dat/ops-report', { params: { query: { start: range[0], end: range[1] } } }))
  })
  return (
    <Space direction='vertical' style={{ width: '100%', paddingTop: 16 }}>
      <Space align='center'>
        <LimitedRangePicker value={range} onChange={setRange} maxDays={maxDays} />
        {error && <Typography.Text theme='error'>{(error as Error).message}</Typography.Text>}
      </Space>
      {data && (
        <>
          <Card title={t('工单')} bordered size='small'>
            <Table
              rowKey='type'
              size='small'
              data={data.tickets}
              empty={t('区间内没有工单')}
              columns={[
                { colKey: 'type', title: t('类型'), width: 110, cell: ({ row }) => t(TICKET_TYPE[row.type] ?? row.type) },
                { colKey: 'created', title: t('创建'), width: 80 },
                { colKey: 'done', title: t('完成'), width: 80 },
                { colKey: 'cancelled', title: t('取消'), width: 80 },
                { colKey: 'wait', title: t('平均等待（领取 − 创建）'), cell: ({ row }) => mins(row.wait_minutes, row.wait_n) },
                { colKey: 'handle', title: t('平均处理（完成 − 领取）'), cell: ({ row }) => mins(row.handle_minutes, row.handle_n) }
              ]}
            />
          </Card>
          <Card title={t('异常')} bordered size='small'>
            <Table
              rowKey='type'
              size='small'
              data={data.exceptions}
              empty={t('区间内没有新异常')}
              columns={[
                { colKey: 'type', title: t('类型'), width: 140, cell: ({ row }) => t(EXCEPTION_TYPE[row.type] ?? row.type) },
                { colKey: 'opened', title: t('新增'), width: 90 },
                { colKey: 'resolved', title: t('自动关闭'), width: 90 },
                { colKey: 'dismissed', title: t('手工关闭'), width: 90 },
                { colKey: 'still_open', title: t('仍未处理'), width: 90 }
              ]}
            />
          </Card>
          <Space style={{ width: '100%' }} align='start' breakLine>
            <Card title={t('预约')} bordered size='small' style={{ minWidth: 300 }}>
              <Descriptions
                column={1}
                items={[
                  { label: t('有效预约（不含取消）'), content: data.reservations.valid },
                  { label: t('到店'), content: data.reservations.arrived },
                  { label: t('爽约'), content: data.reservations.no_show },
                  { label: t('取消'), content: data.reservations.cancelled },
                  { label: t('到店率'), content: pct(data.reservations.arrival_rate) }
                ]}
              />
            </Card>
            <Card title={t('拼团')} bordered size='small' style={{ minWidth: 300 }}>
              <Descriptions
                column={1}
                items={[
                  { label: t('发起'), content: data.parties.created },
                  { label: t('成团'), content: data.parties.formed },
                  { label: t('成团后到店'), content: data.parties.arrived },
                  { label: t('取消'), content: data.parties.cancelled },
                  { label: t('成团率'), content: pct(data.parties.form_rate) },
                  { label: t('成团后到店率'), content: pct(data.parties.arrival_rate) }
                ]}
              />
            </Card>
            <Card title={t('未满足需求')} bordered size='small' style={{ minWidth: 300 }}>
              <Descriptions
                column={1}
                items={[
                  ...Object.entries(data.unmet.by_kind).map(([k, n]) => ({ label: t(UNMET[k] ?? k), content: n })),
                  { label: t('登记合计'), content: data.unmet.total },
                  { label: t('到店人次'), content: data.unmet.visits },
                  { label: t('未满足需求率'), content: pct(data.unmet.rate) }
                ]}
              />
            </Card>
            <Card title={t('租借')} bordered size='small' style={{ minWidth: 300 }}>
              <Descriptions
                column={1}
                items={[
                  { label: t('租出'), content: data.rentals.rented },
                  { label: t('归还'), content: data.rentals.returned },
                  { label: t('丢失'), content: data.rentals.lost },
                  { label: t('当前逾期'), content: data.rentals.overdue_now }
                ]}
              />
            </Card>
          </Space>
          <Typography.Text theme='secondary'>
            {t('按营业日统计。未满足需求率 = 登记 ÷（登记 + 到店人次）；比率分母为 0 时显示"—"。各指标口径见「指标字典」。')}
          </Typography.Text>
        </>
      )}
    </Space>
  )
}
