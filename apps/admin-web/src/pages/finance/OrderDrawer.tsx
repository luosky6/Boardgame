import { useQuery } from '@tanstack/react-query'
import { useState } from 'react'
import { Button, Descriptions, Drawer, Space, Table, Tag, Typography } from 'tdesign-react'
import { api, unwrap } from '../../api'
import { yuan } from '../../money'
import { useSession } from '../../session'
import { fmtTime } from '../common'
import { CHANNEL, REFUND_STATUS, SOURCE, STATUS } from './labels'
import { RefundDialog } from './Refund'

/** 订单详情抽屉（订单、支付、退款、对账各页共用）：明细、支付、团购券、退款记录与退款入口。 */
export function OrderDrawer({ orderId, onClose }: { orderId?: string; onClose: () => void }) {
  const [refunding, setRefunding] = useState(false)
  const { can } = useSession()
  const { data: order } = useQuery({
    queryKey: ['order', orderId],
    enabled: !!orderId,
    queryFn: () => unwrap(api.GET('/api/v1/txn/orders/{order_id}', { params: { path: { order_id: orderId as string } } }))
  })
  return (
    <>
      <Drawer visible={!!orderId} size='560px' header={order ? `订单 ${order.code}` : '订单'} footer={false} onClose={onClose}>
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
    </>
  )
}
