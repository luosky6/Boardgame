import { DictTag } from '../../dicts'
import { dictLabel, dictOptions } from '@boardgame/labels'
import { useQuery } from '@tanstack/react-query'
import { useState } from 'react'
import { Button, DatePicker, Select, Space, Table, Typography } from 'tdesign-react'
import { Truncated } from '../../components/Truncated'
import { api, unwrap } from '../../api'
import { tt, useT } from '../../i18n'
import { yuan } from '../../money'
import { fmtTime } from '../common'
import { OrderDrawer } from './OrderDrawer'

const MAX = 200

function Filters(props: { day: string; setDay: (v: string) => void; channel?: string; setChannel: (v?: string) => void; total: number; count: number; loading: boolean; refetch: () => void }) {
  const { t } = useT()
  return (
    <Space align='center'>
      <DatePicker value={props.day} onChange={(v) => props.setDay(String(v ?? ''))} placeholder={t('营业日')} clearable />
      <Select
        style={{ width: 180 }}
        clearable
        placeholder={t('渠道')}
        value={props.channel}
        onChange={(v) => props.setChannel((v as string) || undefined)}
        options={dictOptions('txn.pay_channel')}
      />
      <Button variant='outline' loading={props.loading} onClick={props.refetch}>
        {t('刷新')}
      </Button>
      <Typography.Text theme='secondary'>{props.count < MAX ? t('合计 {{total}}', { total: yuan(props.total) }) : t('合计 {{total}}（只算显示的 {{n}} 条）', { total: yuan(props.total), n: MAX })}</Typography.Text>
      <Truncated count={props.count} max={MAX} />
    </Space>
  )
}

/** M-08 · 支付：已确认的支付，按确认时间归入营业日（S5d spec §4.3）。 */
export function Payments() {
  const { t } = useT()
  const [day, setDay] = useState('')
  const [channel, setChannel] = useState<string>()
  const [open, setOpen] = useState<string>()
  const { data = [], isFetching, refetch } = useQuery({
    queryKey: ['payments', day, channel],
    queryFn: () => unwrap(api.GET('/api/v1/txn/payments', { params: { query: { business_day: day || undefined, channel, limit: MAX } } }))
  })
  return (
    <Space direction='vertical' style={{ width: '100%', paddingTop: 16 }}>
      <Filters day={day} setDay={setDay} channel={channel} setChannel={setChannel} total={data.reduce((a, p) => a + p.amount_fen, 0)} count={data.length} loading={isFetching} refetch={() => refetch()} />
      <Table
        rowKey='id'
        data={data}
        onRowClick={({ row }) => setOpen(row.order_id)}
        columns={[
          { colKey: 'order_code', title: t('订单号'), width: 160 },
          { colKey: 'channel', title: t('渠道'), width: 140, cell: ({ row }) => dictLabel('txn.pay_channel', row.channel) },
          { colKey: 'amount_fen', title: t('金额'), width: 110, cell: ({ row }) => yuan(row.amount_fen) },
          { colKey: 'by_staff', title: t('登记', { ctx: 'payment' }), width: 90, cell: ({ row }) => (row.by_staff ? t('店员') : t('顾客')) },
          { colKey: 'confirmed_at', title: t('确认时间'), cell: ({ row }) => fmtTime(row.confirmed_at) }
        ]}
      />
      <OrderDrawer orderId={open} onClose={() => setOpen(undefined)} />
    </Space>
  )
}

/** M-08 · 退款：按发起时间归入营业日（处理中的也能查到）。 */
export function Refunds() {
  const { t } = useT()
  const [day, setDay] = useState('')
  const [channel, setChannel] = useState<string>()
  const [open, setOpen] = useState<string>()
  const { data = [], isFetching, refetch } = useQuery({
    queryKey: ['refunds', day, channel],
    queryFn: () => unwrap(api.GET('/api/v1/txn/refunds', { params: { query: { business_day: day || undefined, channel, limit: MAX } } }))
  })
  return (
    <Space direction='vertical' style={{ width: '100%', paddingTop: 16 }}>
      <Filters day={day} setDay={setDay} channel={channel} setChannel={setChannel} total={data.filter((r) => r.status === 'SUCCEEDED').reduce((a, r) => a + r.amount_fen, 0)} count={data.length} loading={isFetching} refetch={() => refetch()} />
      <Table
        rowKey='id'
        data={data}
        onRowClick={({ row }) => setOpen(row.order_id)}
        columns={[
          { colKey: 'order_code', title: t('订单号'), width: 160 },
          { colKey: 'channel', title: t('退回'), width: 200, cell: ({ row }) => (row.paid_channel === row.channel ? dictLabel('txn.pay_channel', row.channel) : t('{{channel}}（原{{paid}}支付）', { channel: dictLabel('txn.pay_channel', row.channel), paid: dictLabel('txn.pay_channel', row.paid_channel) })) },
          { colKey: 'amount_fen', title: t('金额'), width: 100, cell: ({ row }) => yuan(row.amount_fen) },
          { colKey: 'status', title: t('状态'), width: 110, cell: ({ row }) => <DictTag type='txn.refund_status' value={row.status} /> },
          { colKey: 'reason', title: t('原因') },
          { colKey: 'by_name', title: t('经手人'), width: 110, cell: ({ row }) => (row.by_name ? tt(row.by_name) : '—') },
          { colKey: 'created_at', title: t('发起时间'), width: 170, cell: ({ row }) => fmtTime(row.created_at) }
        ]}
      />
      <OrderDrawer orderId={open} onClose={() => setOpen(undefined)} />
    </Space>
  )
}
