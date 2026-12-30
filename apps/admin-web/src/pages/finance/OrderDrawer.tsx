import { DictPill } from '../../dicts'
import { dictLabel } from '@boardgame/labels'
import { useQuery } from '@tanstack/react-query'
import { useState } from 'react'
import { Button, Drawer, Table } from 'tdesign-react'
import { Detail, DetailHead, Empty, Pill, Section } from '../../components/Detail'
import { api, unwrap } from '../../api'
import { useT } from '../../i18n'
import { yuan } from '../../money'
import { lineText } from '../../orderLine'
import { useSession } from '../../session'
import { fmtTime } from '../common'
import { RefundDialog } from './Refund'

/** 订单详情抽屉（订单、支付、退款、对账各页共用）：明细、支付、团购券、退款记录与退款入口。 */
export function OrderDrawer({ orderId, onClose }: { orderId?: string; onClose: () => void }) {
  const { t } = useT()
  const [refunding, setRefunding] = useState(false)
  const { can } = useSession()
  const { data: order } = useQuery({
    queryKey: ['order', orderId],
    enabled: !!orderId,
    queryFn: () => unwrap(api.GET('/api/v1/txn/orders/{order_id}', { params: { path: { order_id: orderId as string } } }))
  })
  return (
    <>
      <Drawer className='detail-drawer' visible={!!orderId} size='600px' header={t('订单详情')} footer={false} onClose={onClose}>
        {order && (
          <Detail>
            <DetailHead
              code={order.code}
              title={yuan(order.total_fen)}
              status={order.overpay_state
                ? (order.overpay_state === 'REFUNDED' ? t('已退款') : order.overpay_state === 'SETTLED' ? t('已收齐，待处理') : t('多收待退'))
                : <DictPill type='txn.order_status' value={order.status} />}
              sub={t('{{source}} · 营业日 {{day}} · {{time}}', { source: dictLabel('txn.order_source', order.source_type), day: order.business_day, time: fmtTime(order.created_at) })}
              actions={
                can('txn.refund') &&
                order.paid_fen > order.refunded_fen &&
                (order.status === 'PAID' || order.overpaid) && (
                  <Button variant='outline' theme='danger' onClick={() => setRefunding(true)}>
                    {t('退款')}
                  </Button>
                )
              }
              stats={[
                { label: t('原价'), value: yuan(order.subtotal_fen) },
                { label: t('改价'), value: yuan(order.adjust_fen) },
                { label: t('已收'), value: yuan(order.paid_fen) },
                { label: t('已退'), value: yuan(order.refunded_fen) }
              ]}
            />
            {order.overpayment_pending_fen > 0 && (
              <Section title={<Pill tone='red'>{t('多收待退')} {yuan(order.overpayment_pending_fen)}</Pill>}>
                <Empty>
                  {order.source_type === 'TOPUP' && order.status !== 'PAID'
                    ? t('充值未入账，请逐笔原路全退后重新充值')
                    : t('请先核对原支付及处理中的退款。')}
                </Empty>
              </Section>
            )}
            <Section title={t('明细 · {{n}}', { n: order.lines.length })} flush={order.lines.length > 0}>
              {order.lines.length === 0 ? (
                <Empty>{t('没有明细')}</Empty>
              ) : (
                <Table
                  rowKey='id'
                  size='small'
                  data={order.lines}
                  columns={[
                    { colKey: 'description', title: t('项目'), cell: ({ row }) => lineText(row) },
                    { colKey: 'reason', title: t('原因'), width: 120, cell: ({ row }) => row.reason ?? '' },
                    { colKey: 'amount_fen', title: t('金额'), width: 100, align: 'right', cell: ({ row }) => yuan(row.amount_fen) }
                  ]}
                />
              )}
            </Section>
            <Section title={t('支付')} flush={order.payments.length > 0}>
              {order.payments.length === 0 ? (
                <Empty>{t('还没有付款')}</Empty>
              ) : (
                <Table
                  rowKey='id'
                  size='small'
                  data={order.payments}
                  columns={[
                    { colKey: 'channel', title: t('渠道'), cell: ({ row }) => dictLabel('txn.pay_channel', row.channel) },
                    { colKey: 'confirmed_at', title: t('确认时间'), cell: ({ row }) => (row.confirmed_at ? fmtTime(row.confirmed_at) : <Pill tone='orange'>{t('待确认')}</Pill>) },
                    { colKey: 'amount_fen', title: t('金额'), width: 100, align: 'right', cell: ({ row }) => yuan(row.amount_fen) }
                  ]}
                />
              )}
            </Section>
            {order.vouchers.length > 0 && (
              <Section title={t('团购券')} flush>
                <Table
                  rowKey='id'
                  size='small'
                  data={order.vouchers}
                  columns={[
                    { colKey: 'platform', title: t('平台'), width: 90 },
                    { colKey: 'code', title: t('券码') },
                    { colKey: 'amount_fen', title: t('抵扣'), width: 90, cell: ({ row }) => yuan(row.amount_fen) },
                    { colKey: 'settle_price_fen', title: t('结算价'), width: 90, cell: ({ row }) => yuan(row.settle_price_fen) },
                    { colKey: 'status', title: t('状态'), width: 80, cell: ({ row }) => (row.status === 'REVERSED' ? <Pill>{t('已撤销', { ctx: 'voucher' })}</Pill> : <Pill tone='green'>{t('已核销')}</Pill>) }
                  ]}
                />
              </Section>
            )}
            {order.refunds.length > 0 && (
              <Section title={t('退款')} flush>
                <Table
                  rowKey='id'
                  size='small'
                  data={order.refunds}
                  columns={[
                    { colKey: 'channel', title: t('退回'), width: 100, cell: ({ row }) => dictLabel('txn.pay_channel', row.channel) },
                    { colKey: 'amount_fen', title: t('金额'), width: 90, cell: ({ row }) => yuan(row.amount_fen) },
                    {
                      colKey: 'status',
                      title: t('状态'),
                      width: 80,
                      cell: ({ row }) => (
                        <DictPill type='txn.refund_status' value={row.status} />
                      )
                    },
                    { colKey: 'reason', title: t('原因'), ellipsis: true },
                    { colKey: 'created_at', title: t('时间'), width: 150, cell: ({ row }) => fmtTime(row.created_at) }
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
