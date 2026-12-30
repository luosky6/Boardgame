import { dictLabel } from '@boardgame/labels'
import { Button, Text, View } from '@tarojs/components'
import { useRouter } from '@tarojs/taro'
import { useEffect, useState } from 'react'
import { nav } from '@/adapters'
import Icon from '@/components/Icon'
import RatePromptSheet from '@/components/RatePromptSheet'
import { useSession } from '@/hooks/useSession'
import { useT } from '@/i18n'
import { ROUTES } from '@/routes'
import { errorText } from '@/services/api'
import { yuan } from '@/services/money'
import { clockOffset, keepPolling } from '@/services/timer'
import { txn, type PaymentStatus } from '@/services/txn'
import { usePageView } from '@/hooks/usePageView'
import './index.scss'

const POLL_MS = 2000

/**
 * C-08 支付结果：轮询后端，以服务端收到并验签的回调为准（客户端"成功"只用来跳到这里）。
 * S16：订单付清后弹出结账后打分（有本次玩过、还没打分的桌游时）。
 */
export default function C08PayResult() {
  usePageView('C-08')
  const { t } = useT()
  const { params } = useRouter()
  const paymentId = params.payment ?? ''
  const code = params.code ?? ''
  const { session } = useSession()
  const [attempt, setAttempt] = useState(0)
  const [result, setResult] = useState<PaymentStatus | string>()
  const [last, setLast] = useState<PaymentStatus>()
  const status = typeof result === 'string' ? undefined : result
  const error = typeof result === 'string' ? result : ''
  const timedOut = result === 'TIMEOUT'

  useEffect(() => {
    if (!session || !paymentId) return
    setResult(undefined)
    setLast((l) => (l?.payment_id === paymentId ? l : undefined)) // 重新查询同一笔时保留订单号
    let alive = true
    let timer: ReturnType<typeof setTimeout> | undefined
    const startedAt = Date.now()
    let expiresAt: string | null | undefined
    let offset = 0
    const tick = async () => {
      try {
        const s = await txn.payment(paymentId)
        if (!alive) return
        setResult(s)
        setLast(s)
        expiresAt = s.expires_at
        offset = clockOffset(s.server_time)
        if (s.status !== 'INITIATED') return
      } catch (e) {
        if (alive) setResult(errorText(e))
      }
      if (!alive) return
      if (keepPolling(expiresAt, startedAt, Date.now() + (expiresAt ? offset : 0))) {
        timer = setTimeout(tick, POLL_MS)
      } else {
        setResult('TIMEOUT')
      }
    }
    tick()
    return () => {
      alive = false
      clearTimeout(timer)
    }
  }, [session, paymentId, attempt])

  const confirmed = status?.status === 'CONFIRMED'
  const closed = status?.status === 'CLOSED' || status?.status === 'FAILED'
  return (
    <View className='page center'>
      {error && (
        <View className='card error'>
          {timedOut ? t('支付结果尚未确认，请查询原支付，勿重复付款。重新查询不会再次扣款。') : error}
        </View>
      )}
      {!status && !error && <View className='card muted'>{t('正在确认…')}</View>}
      {status?.status === 'INITIATED' && <View className='card'>{t('正在等待支付平台确认，请稍候…')}</View>}
      {confirmed && !status.overpaid && status.order_status === 'PAID' && (
        <View className='c08__done'>
          <View className='c08__ok'>
            <Icon name='check' size={64} />
          </View>
          <Text className='c08__title'>{t('已付清，欢迎下次再来')}</Text>
          <Text className='c08__sub'>{t('本次支付 {{amount}}', { amount: yuan(status.amount_fen) })}</Text>
        </View>
      )}
      {confirmed && (status.overpaid || status.order_status !== 'PAID') && (
        <View className='card'>
          <Text className='card__title'>{t('支付成功 {{amount}}', { amount: yuan(status.amount_fen) })}</Text>
          <Text className='muted'>{status.overpaid ? t('此订单曾多收款，请向店员核对退款进度，勿重复付款。') : t('订单还有未付金额')}</Text>
        </View>
      )}
      {closed && <View className='card error'>{t('这笔支付没有完成。如已扣款，请联系店员核对。')}</View>}
      {last && (
        <View className='list c08__info'>
          <View className='list__row'>
            <Text className='muted'>{t('订单号')}</Text>
            <Text>{last.order_code}</Text>
          </View>
          <View className='list__row'>
            <Text className='muted'>{t('支付方式')}</Text>
            <Text>{dictLabel('txn.pay_channel', last.channel)}</Text>
          </View>
          {!confirmed && (
            <View className='list__row'>
              <Text className='muted'>{t('本次支付金额')}</Text>
              <Text>{yuan(last.amount_fen)}</Text>
            </View>
          )}
        </View>
      )}
      <View className='actions'>
        {timedOut && <Button onClick={() => setAttempt((n) => n + 1)}>{t('查询原支付')}</Button>}
        {closed && code && <Button onClick={() => nav.redirect(`${ROUTES.customer.C07Pay}?code=${code}`)}>{t('返回订单')}</Button>}
        <Button type='primary' onClick={() => nav.reLaunch(ROUTES.customer.C01Home)}>
          {t('回到首页')}
        </Button>
      </View>
      <RatePromptSheet when={confirmed && !status.overpaid && status.order_status === 'PAID'} />
    </View>
  )
}
