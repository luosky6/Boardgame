import { useQuery } from '@tanstack/react-query'
import { useState } from 'react'
import { Button, DatePicker, Select, Space, Table, Tag, Typography } from 'tdesign-react'
import { api, unwrap } from '../../api'
import { useT } from '../../i18n'
import { yuan } from '../../money'
import { fmtTime } from '../common'
import { SOURCE, STATUS } from './labels'
import { OrderDrawer } from './OrderDrawer'

/** M-08 · 订单：列表与详情（明细、支付、团购券、退款）。退款按支付逐笔退（S5c）。 */
export function Orders() {
  const { t } = useT()
  const [day, setDay] = useState('')
  const [status, setStatus] = useState<string>()
  const [open, setOpen] = useState<string>()
  const { data = [], isFetching, refetch } = useQuery({
    queryKey: ['orders', day, status],
    queryFn: () =>
      unwrap(api.GET('/api/v1/txn/orders', { params: { query: { business_day: day || undefined, status, limit: 200 } } }))
  })

  return (
    <>
      <Space direction='vertical' style={{ width: '100%', paddingTop: 16 }}>
        <Space align='center'>
          <DatePicker value={day} onChange={(v) => setDay(String(v ?? ''))} placeholder={t('营业日')} clearable />
          <Select
            style={{ width: 160 }}
            clearable
            placeholder={t('状态')}
            value={status}
            onChange={(v) => setStatus((v as string) || undefined)}
            options={Object.entries(STATUS).map(([value, label]) => ({ value, label: t(label) }))}
          />
          <Button variant='outline' loading={isFetching} onClick={() => refetch()}>
            {t('刷新')}
          </Button>
          <Typography.Text theme='secondary'>{t('坏账订单不计入收入；作废的订单只保留记录。')}</Typography.Text>
        </Space>
        <Table
          rowKey='id'
          data={data}
          onRowClick={({ row }) => setOpen(row.id)}
          columns={[
            { colKey: 'code', title: t('订单号'), width: 160 },
            { colKey: 'business_day', title: t('营业日'), width: 120 },
            { colKey: 'source_type', title: t('来源'), width: 120, cell: ({ row }) => t(SOURCE[row.source_type] ?? row.source_type) },
            {
              colKey: 'status',
              title: t('状态'),
              width: 110,
              cell: ({ row }) => (
                <Tag theme={row.status === 'PAID' ? 'success' : row.status === 'OUTSTANDING' ? 'warning' : 'default'}>
                  {t(STATUS[row.status] ?? row.status)}
                </Tag>
              )
            },
            { colKey: 'total_fen', title: t('应收'), width: 110, cell: ({ row }) => yuan(row.total_fen) },
            { colKey: 'paid_fen', title: t('已收'), width: 110, cell: ({ row }) => yuan(row.paid_fen) },
            { colKey: 'refunded_fen', title: t('已退'), width: 110, cell: ({ row }) => (row.refunded_fen ? yuan(row.refunded_fen) : '') },
            { colKey: 'created_at', title: t('创建时间'), cell: ({ row }) => fmtTime(row.created_at) }
          ]}
        />
      </Space>
      <OrderDrawer orderId={open} onClose={() => setOpen(undefined)} />
    </>
  )
}
