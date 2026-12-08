import { useQuery } from '@tanstack/react-query'
import { useState } from 'react'
import { Button, Drawer, Table } from 'tdesign-react'
import { Detail, DetailHead, Empty, Pill, Section } from '../../components/Detail'
import { api, unwrap } from '../../api'
import { yuan } from '../../money'
import { useSession } from '../../session'
import { fmtTime } from '../common'
import { CHANNEL, REFUND_STATUS, SOURCE, STATUS, STATUS_TONE } from './labels'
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
      <Drawer className='detail-drawer' visible={!!orderId} size='600px' header='订单详情' footer={false} onClose={onClose}>
        {order && (
          <Detail>
            <DetailHead
              code={order.code}
              title={yuan(order.total_fen)}
              status={<Pill tone={STATUS_TONE[order.status] ?? 'gray'}>{STATUS[order.status] ?? order.status}</Pill>}
              sub={`${SOURCE[order.source_type] ?? order.source_type} · 营业日 ${order.business_day} · ${fmtTime(order.created_at)}`}
              actions={
                can('txn.refund') &&
                order.paid_fen > order.refunded_fen &&
                ['PAID', 'OUTSTANDING', 'VOIDED'].includes(order.status) && (
                  <Button variant='outline' theme='danger' onClick={() => setRefunding(true)}>
                    退款
                  </Button>
                )
              }
              stats={[
                { label: '原价', value: yuan(order.subtotal_fen) },
                { label: '改价', value: yuan(order.adjust_fen) },
                { label: '已收', value: yuan(order.paid_fen) },
                { label: '已退', value: yuan(order.refunded_fen) }
              ]}
            />
            {order.overpaid && (
              <Section title={<Pill tone='red'>多收待退</Pill>}>
                <Empty>订单作废后又收到了付款（多收），需要退款处理</Empty>
              </Section>
            )}
            <Section title={`明细 · ${order.lines.length}`} flush={order.lines.length > 0}>
              {order.lines.length === 0 ? (
                <Empty>没有明细</Empty>
              ) : (
                <Table
                  rowKey='id'
                  size='small'
                  data={order.lines}
                  columns={[
                    { colKey: 'description', title: '项目' },
                    { colKey: 'reason', title: '原因', width: 120, cell: ({ row }) => row.reason ?? '' },
                    { colKey: 'amount_fen', title: '金额', width: 100, align: 'right', cell: ({ row }) => yuan(row.amount_fen) }
                  ]}
                />
              )}
            </Section>
            <Section title='支付' flush={order.payments.length > 0}>
              {order.payments.length === 0 ? (
                <Empty>还没有付款</Empty>
              ) : (
                <Table
                  rowKey='id'
                  size='small'
                  data={order.payments}
                  columns={[
                    { colKey: 'channel', title: '渠道', cell: ({ row }) => CHANNEL[row.channel] ?? row.channel },
                    { colKey: 'confirmed_at', title: '确认时间', cell: ({ row }) => (row.confirmed_at ? fmtTime(row.confirmed_at) : <Pill tone='orange'>待确认</Pill>) },
                    { colKey: 'amount_fen', title: '金额', width: 100, align: 'right', cell: ({ row }) => yuan(row.amount_fen) }
                  ]}
                />
              )}
            </Section>
            {order.vouchers.length > 0 && (
              <Section title='团购券' flush>
                <Table
                  rowKey='id'
                  size='small'
                  data={order.vouchers}
                  columns={[
                    { colKey: 'platform', title: '平台', width: 90 },
                    { colKey: 'code', title: '券码' },
                    { colKey: 'amount_fen', title: '抵扣', width: 90, cell: ({ row }) => yuan(row.amount_fen) },
                    { colKey: 'settle_price_fen', title: '结算价', width: 90, cell: ({ row }) => yuan(row.settle_price_fen) },
                    { colKey: 'status', title: '状态', width: 80, cell: ({ row }) => (row.status === 'REVERSED' ? <Pill>已撤销</Pill> : <Pill tone='green'>已核销</Pill>) }
                  ]}
                />
              </Section>
            )}
            {order.refunds.length > 0 && (
              <Section title='退款' flush>
                <Table
                  rowKey='id'
                  size='small'
                  data={order.refunds}
                  columns={[
                    { colKey: 'channel', title: '退回', width: 100, cell: ({ row }) => CHANNEL[row.channel] ?? row.channel },
                    { colKey: 'amount_fen', title: '金额', width: 90, cell: ({ row }) => yuan(row.amount_fen) },
                    {
                      colKey: 'status',
                      title: '状态',
                      width: 80,
                      cell: ({ row }) => (
                        <Pill tone={row.status === 'SUCCEEDED' ? 'green' : row.status === 'FAILED' ? 'red' : 'orange'}>{REFUND_STATUS[row.status] ?? row.status}</Pill>
                      )
                    },
                    { colKey: 'reason', title: '原因', ellipsis: true },
                    { colKey: 'created_at', title: '时间', width: 150, cell: ({ row }) => fmtTime(row.created_at) }
                  ]}
                />
              </Section>
            )}
          </Detail>
        )}
      </Drawer>
      {order && refunding && <RefundDialog orderId={order.id} onClose={() => setRefunding(false)} />}
    </>
  )
}
