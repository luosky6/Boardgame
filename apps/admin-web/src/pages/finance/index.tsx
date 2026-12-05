import { useQuery } from '@tanstack/react-query'
import { useState } from 'react'
import { Button, Card, DatePicker, Descriptions, Drawer, Select, Space, Table, Tag, Typography } from 'tdesign-react'
import { api, unwrap } from '../../api'
import { yuan } from '../../money'
import { useSession } from '../../session'
import { fmtTime } from '../common'
import { CHANNEL } from './labels'
import { RefundDialog } from './Refund'

const STATUS: Record<string, string> = {
  QUOTED: '待支付',
  OUTSTANDING: '欠款',
  PAID: '已付清',
  VOIDED: '已作废',
  WRITTEN_OFF: '坏账'
}
const SOURCE: Record<string, string> = {
  CHECKOUT: '结账',
  SEAT_DEBT: '代结账欠款',
  WRITE_OFF: '登记坏账',
  MEMBERSHIP: '会员卡',
  TOPUP: '储值充值',
  PRODUCT: '商品（即付）'
}
const REFUND_STATUS: Record<string, string> = { PENDING: '处理中', SUCCEEDED: '成功', FAILED: '失败' }

/** M-08 财务：订单列表与详情（明细、支付、团购券、退款）。退款按支付逐笔退（S5c）；对账与收入在 S5d。 */
export function FinancePage() {
  const [day, setDay] = useState('')
  const [status, setStatus] = useState<string>()
  const [open, setOpen] = useState<string>()
  const [refunding, setRefunding] = useState(false)
  const { can } = useSession()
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
            { colKey: 'refunded_fen', title: '已退', width: 110, cell: ({ row }) => (row.refunded_fen ? yuan(row.refunded_fen) : '') },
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
                { label: '已收', content: yuan(order.paid_fen) },
                { label: '已退', content: yuan(order.refunded_fen) }
              ]}
            />
            {can('txn.refund') && order.paid_fen > order.refunded_fen && ['PAID', 'OUTSTANDING', 'VOIDED'].includes(order.status) && (
              <Button theme='danger' variant='outline' onClick={() => setRefunding(true)}>
                退款
              </Button>
            )}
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
            {order.vouchers.length > 0 && (
              <>
                <Typography.Title level='h6'>团购券</Typography.Title>
                <Table
                  rowKey='id'
                  size='small'
                  data={order.vouchers}
                  columns={[
                    { colKey: 'platform', title: '平台', width: 90 },
                    { colKey: 'code', title: '券码' },
                    { colKey: 'amount_fen', title: '抵扣', width: 90, cell: ({ row }) => yuan(row.amount_fen) },
                    { colKey: 'settle_price_fen', title: '结算价', width: 90, cell: ({ row }) => yuan(row.settle_price_fen) },
                    { colKey: 'status', title: '状态', width: 80, cell: ({ row }) => (row.status === 'REVERSED' ? '已撤销' : '已核销') }
                  ]}
                />
              </>
            )}
            {order.refunds.length > 0 && (
              <>
                <Typography.Title level='h6'>退款</Typography.Title>
                <Table
                  rowKey='id'
                  size='small'
                  data={order.refunds}
                  columns={[
                    { colKey: 'channel', title: '退回', width: 100, cell: ({ row }) => CHANNEL[row.channel] ?? row.channel },
                    { colKey: 'amount_fen', title: '金额', width: 90, cell: ({ row }) => yuan(row.amount_fen) },
                    { colKey: 'status', title: '状态', width: 70, cell: ({ row }) => REFUND_STATUS[row.status] ?? row.status },
                    { colKey: 'reason', title: '原因' },
                    { colKey: 'created_at', title: '时间', width: 160, cell: ({ row }) => fmtTime(row.created_at) }
                  ]}
                />
              </>
            )}
          </Space>
        )}
      </Drawer>
      {order && refunding && <RefundDialog orderId={order.id} onClose={() => setRefunding(false)} />}
    </Card>
  )
}
