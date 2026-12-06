import { Button, Text, View } from '@tarojs/components'
import { useDidShow, useRouter } from '@tarojs/taro'
import { useEffect, useState } from 'react'
import { confirm, nav, pay, toast, track } from '@/adapters'
import { useSession } from '@/hooks/useSession'
import { ROUTES } from '@/routes'
import { errorText } from '@/services/api'
import { remainText, yuan } from '@/services/money'
import { clockOffset } from '@/services/timer'
import { ORDER_STATUS, txn, type PayOrder } from '@/services/txn'
import { usePageView } from '@/hooks/usePageView'
import { useScanOpen } from '@/hooks/useScanOpen'

const KIND_TITLE: Record<string, string> = {
  SEAT_DEBT: '补缴欠款',
  MEMBERSHIP: '购买会员卡',
  TOPUP: '储值充值',
  PRODUCT: '点单'
}

/**
 * C-07 订单支付（S5a spec §4.3、§4.4）：扫店员出示的订单码或从"我的欠款"进入。
 * 只显示访客编号、分钟和金额；点"微信支付"或"储值支付"才发起支付（S5b 加储值支付）。支付结果以后端回调为准（C-08 等待确认）。
 */
export default function C07Pay() {
  const { params } = useRouter()
  const code = params.code ?? ''
  usePageView('C-07', undefined, code ? 'qr' : 'direct')
  useScanOpen('C-07', 'pay', !!code)
  const { session } = useSession()
  const [order, setOrder] = useState<PayOrder>()
  const [error, setError] = useState('')
  const [offset, setOffset] = useState(0)
  const [now, setNow] = useState(Date.now())
  const [busy, setBusy] = useState(false)

  const load = async () => {
    try {
      const o = await txn.payView(code)
      setOffset(clockOffset(o.server_time))
      setOrder(o)
      setError('')
    } catch (e) {
      setError(errorText(e))
    }
  }
  useDidShow(() => {
    if (session !== undefined && code) load()
  })
  useEffect(() => {
    if (session && code) load()
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [session, code])
  useEffect(() => {
    const t = setInterval(() => setNow(Date.now()), 1000)
    return () => clearInterval(t)
  }, [])

  const payNow = async () => {
    if (!order) return
    track.track('order_pay_click', { channel: 'WECHAT' })
    setBusy(true)
    try {
      const init = await txn.payWechat(code)
      const res = await pay.pay({ orderId: order.code, paymentId: init.payment_id, payload: init.payload })
      if (res.status === 'cancelled') return toast('已取消支付')
      if (res.status === 'failed') return toast(res.message)
      nav.redirect(`${ROUTES.customer.C08PayResult}?payment=${init.payment_id}&code=${code}`)
    } catch (e) {
      toast(errorText(e))
      await load()
    } finally {
      setBusy(false)
    }
  }

  const chooseCoupon = async (couponId: string | null) => {
    setBusy(true)
    try {
      const o = await txn.payCoupon(code, couponId)
      setOrder(o)
      toast(couponId ? '已使用优惠券' : '已不用优惠券')
    } catch (e) {
      toast(errorText(e))
      await load()
    } finally {
      setBusy(false)
    }
  }

  const payWallet = async () => {
    track.track('order_pay_click', { channel: 'WALLET' })
    if (!order) return
    const enough = order.my_wallet_fen >= order.wallet_price_fen
    const msg = enough
      ? `从储值余额扣 ${yuan(order.wallet_price_fen)}`
      : `余额 ${yuan(order.my_wallet_fen)} 不够，先全部扣除，剩余部分再用其他方式支付`
    if (!(await confirm('储值支付', msg))) return
    setBusy(true)
    try {
      const o = await txn.payWallet(code)
      setOrder(o)
      toast(o.status === 'PAID' ? '支付成功' : '已用储值支付一部分')
    } catch (e) {
      toast(errorText(e))
      await load()
    } finally {
      setBusy(false)
    }
  }

  if (error) {
    return (
      <View className='page'>
        <Text className='page__title'>订单支付</Text>
        <View className='card error'>{error}</View>
        <Button onClick={() => nav.backOr(ROUTES.customer.C01Home)}>返回</Button>
      </View>
    )
  }
  if (!order) return <View className='page muted'>加载中…</View>
  const coupons = order.coupons ?? []
  const payable = (order.status === 'QUOTED' || order.status === 'OUTSTANDING') && order.due_fen > 0
  const remain = order.status === 'QUOTED' && order.paid_fen === 0 ? remainText(order.quote_expires_at, now + offset) : null
  return (
    <View className='page'>
      <Text className='page__title'>{KIND_TITLE[order.kind] ?? '订单支付'}</Text>
      <View className='card'>
        <View className='row'>
          <Text className='card__title'>订单 {order.code}</Text>
          <Text className={order.status === 'PAID' ? '' : 'error'}>{ORDER_STATUS[order.status] ?? order.status}</Text>
        </View>
        {order.lines.map((l, i) => (
          <View key={i} className='row'>
            <Text>{l.description}</Text>
            <Text>{yuan(l.amount_fen)}</Text>
          </View>
        ))}
        <View className='row'>
          <Text>合计</Text>
          <Text>{yuan(order.total_fen)}</Text>
        </View>
        {order.paid_fen > 0 && (
          <View className='row'>
            <Text className='muted'>已付</Text>
            <Text className='muted'>{yuan(order.paid_fen)}</Text>
          </View>
        )}
        {payable && (
          <View className='row'>
            <Text>需支付</Text>
            <Text className='card__title error'>{yuan(order.due_fen)}</Text>
          </View>
        )}
        {payable && order.wallet_allowed && order.wallet_price_fen < order.due_fen && (
          <View className='row'>
            <Text className='muted'>用储值支付</Text>
            <Text className='muted'>{yuan(order.wallet_price_fen)}</Text>
          </View>
        )}
        {payable && order.wallet_allowed && order.wallet_cap_fen < order.due_fen && (
          <Text className='muted'>部分商品不能用储值支付，储值最多付原价 {yuan(order.wallet_cap_fen)}，其余请用微信支付</Text>
        )}
        {order.expired && <Text className='error'>报价已过期，请让店员重新报价后再扫码</Text>}
        {remain && <Text className='muted'>请在 {remain} 内完成支付</Text>}
      </View>
      {order.coupon_changeable && coupons.length > 0 && (
        <View className='card'>
          <Text className='card__title'>优惠券</Text>
          {coupons.map((c) => (
            <View
              key={c.id}
              className={`row ${c.off_fen > 0 ? '' : 'muted'}`}
              onClick={() => !busy && !c.current && c.off_fen > 0 && chooseCoupon(c.id)}
            >
              <Text>
                {c.current ? '✓ ' : ''}
                {c.name}
              </Text>
              <Text className={c.current ? 'error' : 'muted'}>{c.off_fen > 0 ? `可减 ${yuan(c.off_fen)}` : '这张订单用不了'}</Text>
            </View>
          ))}
          {coupons.some((c) => c.current) && (
            <View className='row' onClick={() => !busy && chooseCoupon(null)}>
              <Text className='muted'>不用优惠券</Text>
              <Text className='muted'>›</Text>
            </View>
          )}
        </View>
      )}
      {payable && !order.expired && (
        <Button type='primary' loading={busy || undefined} onClick={payNow}>
          微信支付 {yuan(order.due_fen)}
        </Button>
      )}
      {payable && !order.expired && order.wallet_allowed && order.my_wallet_fen > 0 && (
        <Button loading={busy || undefined} onClick={payWallet}>
          储值支付 {yuan(order.wallet_price_fen)}（余额 {yuan(order.my_wallet_fen)}）
        </Button>
      )}
      {order.status === 'PAID' && <View className='card center'>已付清，谢谢光临</View>}
      <Button onClick={() => nav.backOr(ROUTES.customer.C01Home)}>返回</Button>
    </View>
  )
}
