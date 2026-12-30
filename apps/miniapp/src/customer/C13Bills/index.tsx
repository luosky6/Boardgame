import { dictLabel } from '@boardgame/labels'
import { Button, Text, View } from '@tarojs/components'
import { useDidShow, useRouter } from '@tarojs/taro'
import { useState } from 'react'
import { nav, toast } from '@/adapters'
import { useT } from '@/i18n'
import { ROUTES } from '@/routes'
import { errorText } from '@/services/api'
import { yuan } from '@/services/money'
import { lineText } from '@/services/orderLine'
import { clockText, dayText } from '@/services/timer'
import { txn, type Order, type OrderBrief } from '@/services/txn'
import { usePageView } from '@/hooks/usePageView'

const PAGE = 20

/**
 * C-13 我的账单（S5d spec §4.4）：付款人是自己的订单（自己付的、自己的欠款、会员卡、充值、点单）。
 * 不带参数为列表；`?id=` 为详情（明细、支付、团购券、退款）。未付清的可去 C-07 支付。
 */
export default function C13Bills() {
  usePageView('C-13')
  const { params } = useRouter()
  return params.id ? <BillDetail id={params.id} /> : <BillList />
}

/** 多收的订单按后端给的多收状态显示，其余按订单状态（S50）。 */
function useStatusText() {
  const { t } = useT()
  return (o: Pick<OrderBrief, 'status' | 'overpay_state'>) =>
    o.overpay_state ? (o.overpay_state === 'REFUNDED' ? t('已退款') : o.overpay_state === 'SETTLED' ? t('已付清，待店员处理') : t('多收待退')) : dictLabel('txn.order_status', o.status)
}

function BillList() {
  const { t } = useT()
  const statusText = useStatusText()
  const [list, setList] = useState<OrderBrief[]>()
  const [more, setMore] = useState(false)

  const load = async (before?: string) => {
    try {
      const page = await txn.myOrders(before)
      setList((old) => (before ? [...(old ?? []), ...page] : page))
      setMore(page.length === PAGE)
    } catch (e) {
      toast(errorText(e))
    }
  }
  useDidShow(() => {
    load()
  })

  if (!list) return <View className='page muted'>{t('加载中…')}</View>
  if (!list.length) return <View className='page card center muted'>{t('还没有账单')}</View>
  return (
    <View className='page'>
      <View className='card'>
        {list.map((o) => (
          <View key={o.id} className='row' onClick={() => nav.to(`${ROUTES.customer.C13Bills}?id=${o.id}`)}>
            <View>
              <View>
                {dictLabel('txn.order_source', o.source_type)} · {yuan(o.total_fen)}
              </View>
              <Text className='muted'>
                {dayText(o.created_at)} {clockText(o.created_at)} · {o.code}
              </Text>
            </View>
            <Text className={o.status === 'OUTSTANDING' ? 'error' : o.status === 'PAID' ? '' : 'muted'}>
              {statusText(o)}
              {o.refunded_fen > 0 ? ` · ${t('已退 {{amount}}', { amount: yuan(o.refunded_fen) })}` : ''} ›
            </Text>
          </View>
        ))}
      </View>
      {more && <Button onClick={() => load(list[list.length - 1].created_at)}>{t('加载更多')}</Button>}
    </View>
  )
}

function BillDetail({ id }: { id: string }) {
  const { t } = useT()
  const statusText = useStatusText()
  const [order, setOrder] = useState<Order>()
  const [error, setError] = useState('')
  useDidShow(() => {
    txn
      .myOrder(id)
      .then((o) => (setOrder(o), setError('')))
      .catch((e) => setError(errorText(e)))
  })

  if (error) return <View className='page card center error'>{error}</View>
  if (!order) return <View className='page muted'>{t('加载中…')}</View>
  return (
    <View className='page'>
      <View className='card'>
        <View className='row'>
          <Text className='card__title'>
            {dictLabel('txn.order_source', order.source_type)} · {order.code}
          </Text>
          <Text>{statusText(order)}</Text>
        </View>
        <Text className='muted'>
          {dayText(order.created_at)} {clockText(order.created_at)}
        </Text>
        {order.lines.map((l) => (
          <View key={l.id} className='row'>
            <Text>{lineText(l)}</Text>
            <Text>{yuan(l.amount_fen)}</Text>
          </View>
        ))}
        <View className='row'>
          <Text className='card__title'>{t('合计')}</Text>
          <Text className='card__title'>{yuan(order.total_fen)}</Text>
        </View>
      </View>

      {(order.payments.length > 0 || order.refunds.length > 0) && (
        <View className='card'>
          {order.payments
            .filter((p) => p.status === 'CONFIRMED')
            .map((p) => (
              <View key={p.id} className='row'>
                <Text className='muted'>
                  {t('已付')} · {dictLabel('txn.pay_channel', p.channel)}
                  {p.confirmed_at ? ` · ${clockText(p.confirmed_at)}` : ''}
                </Text>
                <Text>{yuan(p.amount_fen)}</Text>
              </View>
            ))}
          {order.vouchers.map((v) => (
            <View key={v.id} className='row'>
              <Text className='muted'>
                {t('团购券')} {v.platform} {v.code}
                {v.status === 'REVERSED' ? t('（已撤销）') : ''}
              </Text>
              <Text className='muted'>{yuan(v.amount_fen)}</Text>
            </View>
          ))}
          {order.refunds.map((r) => (
            <View key={r.id} className='row'>
              <Text className='muted'>
                {t('退款')} · {dictLabel('txn.pay_channel', r.channel)}
                {r.status === 'SUCCEEDED' ? '' : t('（{{status}}）', { status: dictLabel('txn.refund_status', r.status) })}
              </Text>
              <Text>-{yuan(r.amount_fen)}</Text>
            </View>
          ))}
        </View>
      )}

      {order.due_fen > 0 && (
        <Button type='primary' onClick={() => nav.to(`${ROUTES.customer.C07Pay}?code=${order.pay_code}`)}>
          {t('去支付 {{amount}}', { amount: yuan(order.due_fen) })}
        </Button>
      )}
    </View>
  )
}
