import { useQuery } from '@tanstack/react-query'
import { useState } from 'react'
import { Card, DateRangePicker, Descriptions, Space, Table, Typography } from 'tdesign-react'
import { api, unwrap, type Schemas } from '../../api'
import { shift, today } from '../ops/dates'
import { TICKET_TYPE } from '../ops/Work'

type Ratio = Schemas['Ratio']

const EXCEPTION_TYPE: Record<string, string> = {
  DEBT: '欠款',
  BAD_DEBT: '坏账',
  OVERTIME_SEAT: '超时未结账',
  PAYMENT_MISMATCH: '支付金额不符',
  PAID_ON_VOID: '作废后到账',
  RENTAL_OVERDUE: '租借逾期',
  DEVICE_OFFLINE: '设备离线'
}
const UNMET: Record<string, string> = { TABLE_FULL: '满桌被拒', GAME_UNAVAILABLE: '想玩的桌游没有', OTHER: '其他' }

/** 比率：分母为 0 时显示"—"，并给出分子 / 分母 */
const pct = (r: Ratio) => (r.value == null ? '—' : `${(r.value * 100).toFixed(1)}%（${r.numerator}/${r.denominator}）`)
const mins = (v: number | null | undefined, n: number) => (v == null ? '—' : `${v.toFixed(1)} 分钟（${n} 单）`)

/** 运营报表（DAT-08，S13a spec §3）：工单、异常、预约、拼团、未满足需求、租借；口径见指标字典。 */
export function OpsReport() {
  const [range, setRange] = useState<[string, string]>(() => [shift(today(), -6), today()])
  const { data, error } = useQuery({
    queryKey: ['dat-ops-report', range],
    queryFn: () => unwrap(api.GET('/api/v1/dat/ops-report', { params: { query: { start: range[0], end: range[1] } } }))
  })
  return (
    <Space direction='vertical' style={{ width: '100%', paddingTop: 16 }}>
      <Space align='center'>
        <DateRangePicker value={range} onChange={(v) => v.length === 2 && setRange([String(v[0]), String(v[1])])} />
        {error && <Typography.Text theme='error'>{(error as Error).message}</Typography.Text>}
      </Space>
      {data && (
        <>
          <Card title='工单' bordered size='small'>
            <Table
              rowKey='type'
              size='small'
              data={data.tickets}
              empty='区间内没有工单'
              columns={[
                { colKey: 'type', title: '类型', width: 110, cell: ({ row }) => TICKET_TYPE[row.type] ?? row.type },
                { colKey: 'created', title: '创建', width: 80 },
                { colKey: 'done', title: '完成', width: 80 },
                { colKey: 'cancelled', title: '取消', width: 80 },
                { colKey: 'wait', title: '平均等待（领取 − 创建）', cell: ({ row }) => mins(row.wait_minutes, row.wait_n) },
                { colKey: 'handle', title: '平均处理（完成 − 领取）', cell: ({ row }) => mins(row.handle_minutes, row.handle_n) }
              ]}
            />
          </Card>
          <Card title='异常' bordered size='small'>
            <Table
              rowKey='type'
              size='small'
              data={data.exceptions}
              empty='区间内没有新异常'
              columns={[
                { colKey: 'type', title: '类型', width: 140, cell: ({ row }) => EXCEPTION_TYPE[row.type] ?? row.type },
                { colKey: 'opened', title: '新增', width: 90 },
                { colKey: 'resolved', title: '自动关闭', width: 90 },
                { colKey: 'dismissed', title: '手工关闭', width: 90 },
                { colKey: 'still_open', title: '仍未处理', width: 90 }
              ]}
            />
          </Card>
          <Space style={{ width: '100%' }} align='start' breakLine>
            <Card title='预约' bordered size='small' style={{ minWidth: 300 }}>
              <Descriptions
                column={1}
                items={[
                  { label: '有效预约（不含取消）', content: data.reservations.valid },
                  { label: '到店', content: data.reservations.arrived },
                  { label: '爽约', content: data.reservations.no_show },
                  { label: '取消', content: data.reservations.cancelled },
                  { label: '到店率', content: pct(data.reservations.arrival_rate) }
                ]}
              />
            </Card>
            <Card title='拼团' bordered size='small' style={{ minWidth: 300 }}>
              <Descriptions
                column={1}
                items={[
                  { label: '发起', content: data.parties.created },
                  { label: '成团', content: data.parties.formed },
                  { label: '成团后到店', content: data.parties.arrived },
                  { label: '取消', content: data.parties.cancelled },
                  { label: '成团率', content: pct(data.parties.form_rate) },
                  { label: '成团后到店率', content: pct(data.parties.arrival_rate) }
                ]}
              />
            </Card>
            <Card title='未满足需求' bordered size='small' style={{ minWidth: 300 }}>
              <Descriptions
                column={1}
                items={[
                  ...Object.entries(data.unmet.by_kind).map(([k, n]) => ({ label: UNMET[k] ?? k, content: n })),
                  { label: '登记合计', content: data.unmet.total },
                  { label: '到店人次', content: data.unmet.visits },
                  { label: '未满足需求率', content: pct(data.unmet.rate) }
                ]}
              />
            </Card>
            <Card title='租借' bordered size='small' style={{ minWidth: 300 }}>
              <Descriptions
                column={1}
                items={[
                  { label: '租出', content: data.rentals.rented },
                  { label: '归还', content: data.rentals.returned },
                  { label: '丢失', content: data.rentals.lost },
                  { label: '当前逾期', content: data.rentals.overdue_now }
                ]}
              />
            </Card>
          </Space>
          <Typography.Text theme='secondary'>
            按营业日统计。未满足需求率 = 登记 ÷（登记 + 到店人次）；比率分母为 0 时显示"—"。各指标口径见「指标字典」。
          </Typography.Text>
        </>
      )}
    </Space>
  )
}
