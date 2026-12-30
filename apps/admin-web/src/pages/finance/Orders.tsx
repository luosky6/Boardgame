import { DictTag } from '../../dicts'
import { dictLabel, dictOptions } from '@boardgame/labels'
import { useInfiniteQuery } from '@tanstack/react-query'
import { useState } from 'react'
import { Button, DatePicker, Select, Space, Table, Typography } from 'tdesign-react'
import { api, unwrap } from '../../api'
import { useT } from '../../i18n'
import { yuan } from '../../money'
import { fmtTime } from '../common'
import { OrderDrawer } from './OrderDrawer'

const PAGE = 100
/** 状态筛选里多出的一项：不是订单状态，按待退金额筛（S52） */
const OVERPAY = 'OVERPAY_PENDING'

/** M-08 · 订单：列表与详情（明细、支付、团购券、退款）。退款按支付逐笔退（S5c）。 */
export function Orders() {
  const { t } = useT()
  const [day, setDay] = useState('')
  const [status, setStatus] = useState<string>()
  const [open, setOpen] = useState<string>()
  const { data: pages, isFetching, isFetchingNextPage, hasNextPage, fetchNextPage, refetch, error } = useInfiniteQuery({
    queryKey: ['orders', day, status],
    initialPageParam: undefined as string | undefined,
    queryFn: ({ pageParam }) =>
      unwrap(api.GET('/api/v1/txn/orders', { params: { query: { business_day: day || undefined, ...(status === OVERPAY ? { overpay_pending: true } : { status }), limit: PAGE, before_id: pageParam } } })),
    getNextPageParam: (last) => (last.length === PAGE ? last[last.length - 1].id : undefined)
  })
  const data = pages?.pages.flat() ?? []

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
            options={[...dictOptions('txn.order_status'), { value: OVERPAY, label: t('多收待退') }]}
          />
          <Button variant='outline' loading={isFetching} onClick={() => refetch()}>
            {t('刷新')}
          </Button>
          <Typography.Text theme='secondary'>{t('坏账订单不计入收入；作废的订单只保留记录。')}</Typography.Text>
        </Space>
        <Table
          rowKey='id'
          data={data}
          empty={error ? t('没有读出来') : undefined}
          onRowClick={({ row }) => setOpen(row.id)}
          columns={[
            { colKey: 'code', title: t('订单号'), width: 160 },
            { colKey: 'business_day', title: t('营业日'), width: 120 },
            { colKey: 'source_type', title: t('来源'), width: 120, cell: ({ row }) => dictLabel('txn.order_source', row.source_type) },
            {
              colKey: 'status',
              title: t('状态'),
              width: 110,
              cell: ({ row }) => (
                row.overpay_state
                  ? (row.overpay_state === 'REFUNDED' ? t('已退款') : t('多收待退'))
                  : <DictTag type='txn.order_status' value={row.status} />
              )
            },
            { colKey: 'total_fen', title: t('应收'), width: 110, cell: ({ row }) => yuan(row.total_fen) },
            { colKey: 'paid_fen', title: t('已收'), width: 110, cell: ({ row }) => yuan(row.paid_fen) },
            { colKey: 'refunded_fen', title: t('已退'), width: 110, cell: ({ row }) => (row.refunded_fen ? yuan(row.refunded_fen) : '') },
            { colKey: 'created_at', title: t('创建时间'), cell: ({ row }) => fmtTime(row.created_at) }
          ]}
        />
        <Space align='center'>
          {hasNextPage && (
            <Button variant='outline' loading={isFetchingNextPage} onClick={() => fetchNextPage()}>
              {t('加载更多')}
            </Button>
          )}
          {data.length > 0 && (
            <Typography.Text theme='secondary'>{hasNextPage ? t('已显示 {{n}} 张，还有更早的', { n: data.length }) : t('共 {{n}} 张，已全部显示', { n: data.length })}</Typography.Text>
          )}
        </Space>
      </Space>
      <OrderDrawer orderId={open} onClose={() => setOpen(undefined)} />
    </>
  )
}
