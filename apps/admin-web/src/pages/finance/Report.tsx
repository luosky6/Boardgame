import { useQuery } from '@tanstack/react-query'
import { useState } from 'react'
import { Button, Space, Table, Typography } from 'tdesign-react'
import { api, unwrap, type Schemas } from '../../api'
import { useT } from '../../i18n'
import { LimitedRangePicker } from '../../components/LimitedRangePicker'
import { useReportMaxDays } from '../../limits'
import { yuan } from '../../money'
import { dictOptions } from '@boardgame/labels'

type Row = Schemas['DailyReport']

function today(): string {
  return new Date().toLocaleDateString('sv-SE', { timeZone: 'Asia/Shanghai' })
}
function shift(day: string, n: number): string {
  const d = new Date(`${day}T00:00:00Z`)
  d.setUTCDate(d.getUTCDate() + n)
  return d.toISOString().slice(0, 10)
}

const money = (key: keyof Row) => ({ row }: { row: Row }) => yuan(row[key] as number)

/** M-08 · 收入日报（TXN-10）：口径见 metrics.md §3；后端实时计算，前端只展示。 */
export function DailyReportPage() {
  const { t } = useT()
  const maxDays = useReportMaxDays()
  const [range, setRange] = useState<[string, string]>(() => [shift(today(), -6), today()])
  const { data, isFetching, refetch, error } = useQuery({
    queryKey: ['report-daily', range],
    queryFn: () => unwrap(api.GET('/api/v1/txn/reports/daily', { params: { query: { from: range[0], to: range[1] } } }))
  })
  const rows = data ? [...data.days, { ...data.total, business_day: t('合计') } as unknown as Row] : []
  const channels = dictOptions('txn.pay_channel')

  return (
    <Space direction='vertical' style={{ width: '100%', paddingTop: 16 }}>
      <Space align='center'>
        <LimitedRangePicker value={range} onChange={setRange} maxDays={maxDays} />
        <Button variant='outline' loading={isFetching} onClick={() => refetch()}>
          {t('刷新')}
        </Button>
        {error && <Typography.Text theme='error'>{(error as Error).message}</Typography.Text>}
      </Space>
      <Typography.Text theme='secondary'>
        {t('经营收入 = 时长费 + 商品 + 优惠（负数）− 储值赠送抵扣 − 团购券差价 + 会员卡摊销 + 租借费用 − 退款 + 没收的押金（预约、租借）。储值充值、售卡收款、押金收款不算经营收入。')}{maxDays ? ' ' + t('最长 {{count}} 天。', { count: maxDays }) : ''}
      </Typography.Text>
      <Typography.Title level='h6'>{t('经营收入')}</Typography.Title>
      <Table
        rowKey='business_day'
        size='small'
        tableContentWidth='1500px'
        data={rows}
        columns={[
          { colKey: 'business_day', title: t('营业日'), width: 110, fixed: 'left' },
          { colKey: 'seat_time_fen', title: t('时长费'), cell: money('seat_time_fen') },
          { colKey: 'product_fen', title: t('商品'), cell: money('product_fen') },
          { colKey: 'member_discount_fen', title: t('会员优惠'), cell: money('member_discount_fen') },
          { colKey: 'promotion_discount_fen', title: t('促销与优惠券'), cell: money('promotion_discount_fen') },
          { colKey: 'wallet_discount_fen', title: t('储值折扣'), cell: money('wallet_discount_fen') },
          { colKey: 'adjustment_fen', title: t('改价'), cell: money('adjustment_fen') },
          { colKey: 'wallet_bonus_fen', title: t('赠送抵扣'), cell: money('wallet_bonus_fen') },
          { colKey: 'voucher_diff_fen', title: t('团购差价'), cell: money('voucher_diff_fen') },
          { colKey: 'membership_fen', title: t('会员卡摊销'), cell: money('membership_fen') },
          { colKey: 'rental_fen', title: t('租借'), cell: money('rental_fen') },
          { colKey: 'refund_fen', title: t('退款'), cell: money('refund_fen') },
          { colKey: 'deposit_forfeited_fen', title: t('押金没收'), cell: money('deposit_forfeited_fen') },
          { colKey: 'revenue_fen', title: t('经营收入'), cell: ({ row }) => <b>{yuan(row.revenue_fen)}</b> }
        ]}
      />
      <Typography.Title level='h6'>{t('收款与资金')}</Typography.Title>
      <Table
        rowKey='business_day'
        size='small'
        tableContentWidth='1500px'
        data={rows}
        columns={[
          { colKey: 'business_day', title: t('营业日'), width: 110, fixed: 'left' },
          ...channels.map(({ value: ch, label }) => ({
            colKey: `c_${ch}`,
            title: label,
            cell: ({ row }: { row: Row }) => yuan(row.collected?.[ch] ?? 0)
          })),
          { colKey: 'membership_sales_fen', title: t('售卡收款'), cell: money('membership_sales_fen') },
          { colKey: 'topup_principal_fen', title: t('充值本金'), cell: money('topup_principal_fen') },
          { colKey: 'topup_bonus_fen', title: t('充值赠送'), cell: money('topup_bonus_fen') },
          { colKey: 'debt_new_fen', title: t('新增欠款'), cell: money('debt_new_fen') },
          { colKey: 'debt_repaid_fen', title: t('补缴'), cell: money('debt_repaid_fen') }
        ]}
      />
      {data && (
        <Typography.Text>
          {t('当前全店储值余额：本金 {{principal}}，赠送 {{bonus}}；欠款余额 {{debt}}', { principal: yuan(data.wallet_principal_fen), bonus: yuan(data.wallet_bonus_fen), debt: yuan(data.debt_outstanding_fen) })}
        </Typography.Text>
      )}
    </Space>
  )
}
