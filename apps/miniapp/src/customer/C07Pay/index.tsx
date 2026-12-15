import { Text, View } from '@tarojs/components'
import { useDidShow, useRouter } from '@tarojs/taro'
import { useEffect, useState } from 'react'
import { confirm, nav, pay, toast, track } from '@/adapters'
import Icon from '@/components/Icon'
import { useSession } from '@/hooks/useSession'
import { N_, useT } from '@/i18n'
import { ROUTES } from '@/routes'
import { errorText } from '@/services/api'
import { remainText, yuan } from '@/services/money'
import { clockOffset } from '@/services/timer'
import { ORDER_STATUS, txn, type PayOrder } from '@/services/txn'
import { usePageView } from '@/hooks/usePageView'
import { useScanOpen } from '@/hooks/useScanOpen'
import './index.scss'

const KIND_TITLE: Record<string, string> = {
  SEAT_DEBT: N_('补缴欠款'),
  MEMBERSHIP: N_('购买会员卡'),
  TOPUP: N_('储值充值'),
  PRODUCT: N_('点单')
}

/**
 * C-07 订单支付（S5a spec §4.3、§4.4）：扫店员出示的订单码或从"我的欠款"进入。
 * S14c：顶部报价倒计时、应付金额头卡、明细、底部固定支付条。
 * 只显示访客编号、分钟和金额；点"微信支付"或"储值支付"才发起支付（S5b 加储值支付）。支付结果以后端回调为准（C-08 等待确认）。
 */
export default function C07Pay() {
  const { t } = useT()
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
  const [picking, setPicking] = useState(false)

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
    const timer = setInterval(() => setNow(Date.now()), 1000)
    return () => clearInterval(timer)
  }, [])

  const payNow = async () => {
    if (!order) return
    track.track('order_pay_click', { channel: 'WECHAT' })
    setBusy(true)
    try {
      const init = await txn.payWechat(code)
      const res = await pay.pay({ orderId: order.code, paymentId: init.payment_id, payload: init.payload })
      if (res.status === 'cancelled') return toast(t('已取消支付'))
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
      setPicking(false)
      toast(couponId ? t('已使用优惠券') : t('已不用优惠券'))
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
      ? t('从储值余额扣 {{amount}}', { amount: yuan(order.wallet_price_fen) })
      : t('余额 {{amount}} 不够，先全部扣除，剩余部分再用其他方式支付', { amount: yuan(order.my_wallet_fen) })
    if (!(await confirm(t('储值支付'), msg))) return
    setBusy(true)
    try {
      const o = await txn.payWallet(code)
      setOrder(o)
      toast(o.status === 'PAID' ? t('支付成功') : t('已用储值支付一部分'))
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
        <View className='card error'>{error}</View>
        <View className='btn btn--soft' onClick={() => nav.backOr(ROUTES.customer.C01Home)}>
          {t('返回')}
        </View>
      </View>
    )
  }
  if (!order) return <View className='page muted'>{t('加载中…')}</View>
  const coupons = order.coupons ?? []
  const swap = order.coupon_changeable && coupons.length > 0
  const isCouponLine = (d: string) => d.startsWith('优惠券') // i18n-exempt 判断后端生成的订单行文字
  const hasCouponLine = order.lines.some((l) => isCouponLine(l.description))
  const payable = (order.status === 'QUOTED' || order.status === 'OUTSTANDING') && order.due_fen > 0
  const remain = order.status === 'QUOTED' && order.paid_fen === 0 ? remainText(order.quote_expires_at, now + offset) : null
  const canPay = payable && !order.expired
  const wallet = canPay && order.wallet_allowed && order.my_wallet_fen > 0
  return (
    <View className={`page c07 ${canPay ? 'page--with-bar' : ''}`}>
      {/* 定稿 C-07：报价倒计时在页头右侧 */}
      {remain && (
        <View className='nav-aside nav-aside--warn'>
          <Icon name='clock' size={26} />
          <Text>{t('报价有效 {{remain}}', { remain })}</Text>
        </View>
      )}
      {order.expired && <View className='note note--warn c07__gap'>{t('报价已过期，请让店员重新报价后再扫码')}</View>}
      <View className='card c07__head'>
        <View className='row'>
          <Text className='c07__kind'>{t(KIND_TITLE[order.kind] ?? N_('订单支付'))}</Text>
          <Text className={`tag ${order.status === 'PAID' ? 'tag--success' : 'tag--warning'}`}>{ORDER_STATUS[order.status] ? t(ORDER_STATUS[order.status]) : order.status}</Text>
        </View>
        <Text className='muted'>{t('订单 {{code}}', { code: order.code })}</Text>
      </View>
      <View className='card'>
        {order.lines.map((l, i) => (
          <View key={i} className='row c07__line'>
            {isCouponLine(l.description) ? (
              <Text>
                {l.description.replace(/^优惠券（(.*)）$/, (_m, name) => `${t('优惠券')} · ${name}`) /* i18n-exempt 解析后端订单行文字 */}
                {swap && (
                  <Text className='c07__swap' onClick={() => setPicking(!picking)}>
                    {' '}
                    {t('换券 ›')}
                  </Text>
                )}
              </Text>
            ) : (
              <Text>{l.description}</Text>
            )}
            <Text className={l.amount_fen < 0 ? 'c07__off' : ''}>{l.amount_fen < 0 ? `−${yuan(-l.amount_fen)}` : yuan(l.amount_fen)}</Text>
          </View>
        ))}
        {swap && !hasCouponLine && (
          <View className='row c07__line'>
            <Text>
              {t('优惠券')} ·{' '}
              <Text className='c07__swap' onClick={() => setPicking(!picking)}>
                {t('选券 ›')}
              </Text>
            </Text>
            <Text className='muted'>{t('未使用')}</Text>
          </View>
        )}
        {swap && picking && (
          <View className='c07__picker'>
            {coupons.map((c) => (
              <View
                key={c.id}
                className={`row c07__line ${c.off_fen > 0 ? '' : 'muted'}`}
                onClick={() => !busy && !c.current && c.off_fen > 0 && chooseCoupon(c.id)}
              >
                <Text>
                  {c.current ? '✓ ' : ''}
                  {c.name}
                </Text>
                <Text className={c.current ? 'c07__off' : 'muted'}>{c.off_fen > 0 ? t('可减 {{amount}}', { amount: yuan(c.off_fen) }) : t('这张订单用不了')}</Text>
              </View>
            ))}
            {coupons.some((c) => c.current) && (
              <View className='row c07__line' onClick={() => !busy && chooseCoupon(null)}>
                <Text className='muted'>{t('不用优惠券')}</Text>
                <Text className='muted'>›</Text>
              </View>
            )}
          </View>
        )}
        <View className='row c07__sum'>
          <Text>{payable ? t('应付') : t('合计')}</Text>
          <Text className='c07__amount'>{yuan(payable ? order.due_fen : order.total_fen)}</Text>
        </View>
        {order.paid_fen > 0 && (
          <View className='row'>
            <Text className='muted'>{t('已付')}</Text>
            <Text className='muted'>{yuan(order.paid_fen)}</Text>
          </View>
        )}
        {payable && order.paid_fen > 0 && (
          <View className='row'>
            <Text className='muted'>{t('订单合计')}</Text>
            <Text className='muted'>{yuan(order.total_fen)}</Text>
          </View>
        )}
        {payable && order.wallet_allowed && order.wallet_price_fen < order.due_fen && (
          <View className='row'>
            <Text className='muted'>{t('用储值支付')}</Text>
            <Text className='muted'>{yuan(order.wallet_price_fen)}</Text>
          </View>
        )}
        {payable && order.wallet_allowed && order.wallet_cap_fen < order.due_fen && (
          <Text className='muted'>{t('部分商品不能用储值支付，储值最多付原价 {{amount}}，其余请用微信支付', { amount: yuan(order.wallet_cap_fen) })}</Text>
        )}
      </View>
      <Text className='c07__note'>{t('金额以门店系统的报价为准；报价过期请让店员重新报价。付款后以系统确认为准，确认前显示“处理中”。')}</Text>
      {order.status === 'PAID' && <View className='card center c07__done'>{t('已付清，谢谢光临')}</View>}
      {!canPay && (
        <View className='btn btn--ghost' onClick={() => nav.backOr(ROUTES.customer.C01Home)}>
          {t('返回')}
        </View>
      )}
      {canPay && (
        <View className='bottom-bar c07__bar'>
          {wallet && (
            <View className={`btn btn--soft ${busy ? 'btn--disabled' : ''}`} onClick={() => !busy && payWallet()}>
              <Text>{t('储值支付')} {yuan(order.wallet_price_fen)}</Text>
              <Text className='c07__balance'>{t('余额')} {yuan(order.my_wallet_fen)}</Text>
            </View>
          )}
          <View className={`btn btn--primary ${busy ? 'btn--disabled' : ''}`} onClick={() => !busy && payNow()}>
            {busy ? t('处理中…') : `${t('微信支付')} ${yuan(order.due_fen)}`}
          </View>
        </View>
      )}
    </View>
  )
}
