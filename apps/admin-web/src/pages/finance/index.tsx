import { useQuery } from '@tanstack/react-query'
import { useState } from 'react'
import { Button, Card, DatePicker, Descriptions, Drawer, Select, Space, Table, Tag, Typography } from 'tdesign-react'
import { api, unwrap } from '../../api'
import { yuan } from '../../money'
import { fmtTime } from '../common'

const STATUS: Record<string, string> = {
  QUOTED: '待支付',
  OUTSTANDING: '欠款',
  PAID: '已付清',
  VOIDED: '已作废',
  WRITTEN_OFF: '坏账'
}
const SOURCE: Record<string, string> = { CHECKOUT: '结账', SEAT_DEBT: '代结账欠款', WRITE_OFF: '登记坏账' }
const CHANNEL: Record<string, string> = { WECHAT: '微信支付', CASH: '现金', OTHER_OFFLINE: '店内收款码 / 其他' }

/** M-08 财务（S5a 部分）：订单列表与详情（明细行、改价行、支付）。退款、对账在 S8。 */
export function FinancePage() {
  const [day, setDay] = useState('')
  const [status, setStatus] = useState<string>()
  const [open, setOpen] = useState<string>()
  const { data = [], isFetching, refetch } = useQuery({
    queryKey: ['orders', day, status],
    queryFn: () =>
      unwrap(api.GET('/api/v1/txn/orders', { params: { query: { business_day: day || undefined, status, limit: 200 } } }))
  })
  const { data: order } = useQuery({
    queryKey: ['order', open],
    enabled: !!open,
    queryFn: () => unwrap(api.GET('/api/v1/txn/orders/{order_id}', { params: { path: { order_id: open as string } } }))
  })

  return (
    <Card title='M-08 财务 · 订单'>
      <Space direction='vertical' style={{ width: '100%' }}>
        <Space align='center'>
          <DatePicker value={day} onChange={(v) => setDay(String(v ?? ''))} placeholder='营业日' clearable />
          <Select
            style={{ width: 160 }}
            clearable
            placeholder='状态'
            value={status}
            onChange={(v) => setStatus((v as string) || undefined)}
            options={Object.entries(STATUS).map(([value, label]) => ({ value, label }))}
          />
          <Button variant='outline' loading={isFetching} onClick={() => refetch()}>
            刷新
          </Button>
          <Typography.Text theme='secondary'>坏账订单不计入收入；作废的订单只保留记录。</Typography.Text>
        </Space>
        <Table
          rowKey='id'
          data={data}
          onRowClick={({ row }) => setOpen(row.id)}
          columns={[
            { colKey: 'code', title: '订单号', width: 160 },
            { colKey: 'business_day', title: '营业日', width: 120 },
            { colKey: 'source_type', title: '来源', width: 120, cell: ({ row }) => SOURCE[row.source_type] ?? row.source_type },
            {
              colKey: 'status',
              title: '状态',
              width: 100,
              cell: ({ row }) => (
                <Tag theme={row.status === 'PAID' ? 'success' : row.status === 'OUTSTANDING' ? 'warning' : 'default'}>
                  {STATUS[row.status] ?? row.status}
                </Tag>
              )
            },
            { colKey: 'total_fen', title: '应收', width: 110, cell: ({ row }) => yuan(row.total_fen) },
            { colKey: 'paid_fen', title: '已收', width: 110, cell: ({ row }) => yuan(row.paid_fen) },
            { colKey: 'created_at', title: '创建时间', cell: ({ row }) => fmtTime(row.created_at) }
          ]}
        />
      </Space>
      <Drawer visible={!!open} size='560px' header={order ? `订单 ${order.code}` : '订单'} footer={false} onClose={() => setOpen(undefined)}>
        {order && (
          <Space direction='vertical' style={{ width: '100%' }}>
            {order.overpaid && <Tag theme='danger'>订单作废后收到付款（多收），需要退款处理</Tag>}
            <Descriptions
              column={2}
              items={[
                { label: '状态', content: STATUS[order.status] ?? order.status },
                { label: '来源', content: SOURCE[order.source_type] ?? order.source_type },
                { label: '营业日', content: order.business_day },
                { label: '创建', content: fmtTime(order.created_at) },
                { label: '原价', content: yuan(order.subtotal_fen) },
                { label: '改价', content: yuan(order.adjust_fen) },
                { label: '应收', content: yuan(order.total_fen) },
                { label: '已收', content: yuan(order.paid_fen) }
              ]}
            />
            <Typography.Title level='h6'>明细</Typography.Title>
            <Table
              rowKey='id'
              size='small'
              data={order.lines}
              columns={[
                { colKey: 'description', title: '项目' },
                { colKey: 'reason', title: '原因', width: 120, cell: ({ row }) => row.reason ?? '' },
                { colKey: 'amount_fen', title: '金额', width: 100, cell: ({ row }) => yuan(row.amount_fen) }
              ]}
            />
            <Typography.Title level='h6'>支付</Typography.Title>
            <Table
              rowKey='id'
              size='small'
              data={order.payments}
              empty='暂无'
              columns={[
                { colKey: 'channel', title: '渠道', cell: ({ row }) => CHANNEL[row.channel] ?? row.channel },
                { colKey: 'amount_fen', title: '金额', width: 100, cell: ({ row }) => yuan(row.amount_fen) },
                {
                  colKey: 'confirmed_at',
                  title: '确认时间',
                  cell: ({ row }) => (row.confirmed_at ? fmtTime(row.confirmed_at) : '')
                }
              ]}
            />
          </Space>
        )}
      </Drawer>
    </Card>
  )
}
