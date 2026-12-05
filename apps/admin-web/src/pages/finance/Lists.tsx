import { useQuery } from '@tanstack/react-query'
import { useState } from 'react'
import { Button, DatePicker, Select, Space, Table, Typography } from 'tdesign-react'
import { api, unwrap } from '../../api'
import { yuan } from '../../money'
import { fmtTime } from '../common'
import { CHANNEL, REFUND_STATUS } from './labels'
import { OrderDrawer } from './OrderDrawer'

const channelOptions = Object.entries(CHANNEL).map(([value, label]) => ({ value, label }))

function Filters(props: { day: string; setDay: (v: string) => void; channel?: string; setChannel: (v?: string) => void; total: number; loading: boolean; refetch: () => void }) {
  return (
    <Space align='center'>
      <DatePicker value={props.day} onChange={(v) => props.setDay(String(v ?? ''))} placeholder='营业日' clearable />
      <Select
        style={{ width: 180 }}
        clearable
        placeholder='渠道'
        value={props.channel}
        onChange={(v) => props.setChannel((v as string) || undefined)}
        options={channelOptions}
      />
      <Button variant='outline' loading={props.loading} onClick={props.refetch}>
        刷新
      </Button>
      <Typography.Text theme='secondary'>合计 {yuan(props.total)}（最多显示 200 条）</Typography.Text>
    </Space>
  )
}

/** M-08 · 支付：已确认的支付，按确认时间归入营业日（S5d spec §4.3）。 */
export function Payments() {
  const [day, setDay] = useState('')
  const [channel, setChannel] = useState<string>()
  const [open, setOpen] = useState<string>()
  const { data = [], isFetching, refetch } = useQuery({
    queryKey: ['payments', day, channel],
    queryFn: () => unwrap(api.GET('/api/v1/txn/payments', { params: { query: { business_day: day || undefined, channel } } }))
  })
  return (
    <Space direction='vertical' style={{ width: '100%', paddingTop: 16 }}>
      <Filters day={day} setDay={setDay} channel={channel} setChannel={setChannel} total={data.reduce((a, p) => a + p.amount_fen, 0)} loading={isFetching} refetch={() => refetch()} />
      <Table
        rowKey='id'
        data={data}
        onRowClick={({ row }) => setOpen(row.order_id)}
        columns={[
          { colKey: 'order_code', title: '订单号', width: 160 },
          { colKey: 'channel', title: '渠道', width: 140, cell: ({ row }) => CHANNEL[row.channel] ?? row.channel },
          { colKey: 'amount_fen', title: '金额', width: 110, cell: ({ row }) => yuan(row.amount_fen) },
          { colKey: 'by_staff', title: '登记', width: 90, cell: ({ row }) => (row.by_staff ? '店员' : '顾客') },
          { colKey: 'confirmed_at', title: '确认时间', cell: ({ row }) => fmtTime(row.confirmed_at) }
        ]}
      />
      <OrderDrawer orderId={open} onClose={() => setOpen(undefined)} />
    </Space>
  )
}

/** M-08 · 退款：按发起时间归入营业日（处理中的也能查到）。 */
export function Refunds() {
  const [day, setDay] = useState('')
  const [channel, setChannel] = useState<string>()
  const [open, setOpen] = useState<string>()
  const { data = [], isFetching, refetch } = useQuery({
    queryKey: ['refunds', day, channel],
    queryFn: () => unwrap(api.GET('/api/v1/txn/refunds', { params: { query: { business_day: day || undefined, channel } } }))
  })
  return (
    <Space direction='vertical' style={{ width: '100%', paddingTop: 16 }}>
      <Filters day={day} setDay={setDay} channel={channel} setChannel={setChannel} total={data.filter((r) => r.status === 'SUCCEEDED').reduce((a, r) => a + r.amount_fen, 0)} loading={isFetching} refetch={() => refetch()} />
      <Table
        rowKey='id'
        data={data}
        onRowClick={({ row }) => setOpen(row.order_id)}
        columns={[
          { colKey: 'order_code', title: '订单号', width: 160 },
          { colKey: 'channel', title: '退回', width: 140, cell: ({ row }) => CHANNEL[row.channel] ?? row.channel },
          { colKey: 'amount_fen', title: '金额', width: 100, cell: ({ row }) => yuan(row.amount_fen) },
          { colKey: 'status', title: '状态', width: 80, cell: ({ row }) => REFUND_STATUS[row.status] ?? row.status },
          { colKey: 'reason', title: '原因' },
          { colKey: 'created_at', title: '发起时间', width: 170, cell: ({ row }) => fmtTime(row.created_at) }
        ]}
      />
      <OrderDrawer orderId={open} onClose={() => setOpen(undefined)} />
    </Space>
  )
}
