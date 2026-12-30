import { dictLabel } from '@boardgame/labels'
import { Button, Text, View } from '@tarojs/components'
import { useDidHide, useDidShow, useRouter } from '@tarojs/taro'
import { useCallback, useEffect, useRef, useState } from 'react'
import { confirm, nav, scan, toast } from '@/adapters'
import { N_, useT } from '@/i18n'
import CustomerPanel from '@/components/CustomerPanel'
import Icon from '@/components/Icon'
import OrderPanel from '@/components/OrderPanel'
import PendingList from '@/components/PendingList'
import TabBar from '@/components/TabBar'
import { useSession } from '@/hooks/useSession'
import { ROUTES, STAFF_TABS } from '@/routes'
import { errorText } from '@/services/api'
import { mbr, type MemberPanel } from '@/services/mbr'
import { yuan } from '@/services/money'
import { cachedUserId } from '@/services/session'
import { ses, type Checkout, type CheckoutBrief } from '@/services/ses'
import { clockOffset, clockText } from '@/services/timer'
import { txn, type Order, type UserDebts } from '@/services/txn'
import { usePageView } from '@/hooks/usePageView'
import MessageBell from '@/components/MessageBell'
import './index.scss'

const POLL_MS = 5000

/**
 * S-07 收款核销（S5a spec §4.3、§4.6）：
 * - 列表：没收到结果的操作（S52）；未完成的结账单；扫顾客会员码看顾客面板（会员卡、余额、学生资格、欠款；S5b），扫码只识别身份。
 * - ?id=<结账单>：报价明细、收款、订单码、改价、取消结账、重新报价；付清后玩家自动结束。
 * - ?order=<订单>：单张订单（欠款补缴）。
 */
export default function S07Checkout() {
  usePageView('S-07')
  const { t } = useT()
  const { params } = useRouter()
  const checkoutId = params.id ?? ''
  const orderId = params.order ?? ''
  const { session, can } = useSession({ staff: true })
  const [list, setList] = useState<CheckoutBrief[]>()
  const [checkout, setCheckout] = useState<Checkout>()
  const [order, setOrder] = useState<Order>()
  const [debts, setDebts] = useState<UserDebts>()
  const [member, setMember] = useState<MemberPanel>()
  const [offset, setOffset] = useState(0)
  const [busy, setBusy] = useState(false)
  const timer = useRef<ReturnType<typeof setInterval>>()

  const load = useCallback(async () => {
    try {
      if (checkoutId) {
        const c = await ses.checkout(checkoutId)
        setOffset(clockOffset(c.server_time))
        setCheckout(c)
        setOrder(c.order)
      } else if (orderId) {
        const o = await txn.order(orderId)
        setOffset(clockOffset(o.server_time))
        setOrder(o)
      } else {
        setList(await ses.checkouts())
      }
    } catch (e) {
      toast(errorText(e))
    }
  }, [checkoutId, orderId])

  const stop = () => {
    if (timer.current) clearInterval(timer.current)
    timer.current = undefined
  }
  useDidShow(() => {
    load()
    stop()
    timer.current = setInterval(load, POLL_MS)
  })
  useDidHide(stop)
  useEffect(() => stop, [])

  const act = async (fn: () => Promise<Checkout>, done: string) => {
    setBusy(true)
    try {
      const c = await fn()
      setCheckout(c)
      setOrder(c.order)
      toast(done)
    } catch (e) {
      toast(errorText(e))
    } finally {
      setBusy(false)
    }
  }

  const lookup = async () => {
    const result = await scan.scan()
    if (!result) return
    try {
      const [m, d] = await Promise.all([mbr.lookup(result.value), txn.lookupDebts(result.value)])
      setMember(m)
      setDebts(d)
    } catch (e) {
      toast(errorText(e))
    }
  }

  // ---------- 单张订单 / 结账单 ----------
  if (checkoutId || orderId) {
    if (!order) return <View className='page muted'>{t('加载中…')}</View>
    const open = checkout?.status === 'OPEN'
    const unpaid = order.status === 'QUOTED' && order.paid_fen === 0 && !order.payment_in_progress
    const paid = order.status === 'PAID'
    const STEPS = [N_('选玩家'), N_('截止'), N_('报价'), N_('收款')]
    const tables = [...new Set(checkout?.seats.map((x) => x.table_code) ?? [])]
    const endAt = checkout?.seats[0]?.billing_end_at
    // 截止时间就是此刻（报价刚生成）时标"现在"；只是显示判断
    const isNow = !!endAt && Math.abs(new Date(endAt).getTime() - (Date.now() + offset)) < 90000
    const showBar = open && can('ses.checkout.assist') && unpaid
    return (
      <View className={`page s07 ${showBar ? 'page--with-bar' : ''}`}>
        <MessageBell />
        <Text className='page__title'>{checkout ? t('收款核销') : t('订单')}</Text>
        {checkout && (
          <View className='steps'>
            {STEPS.map((step, i) => {
              const done = i < 3 || paid
              return (
                <View key={step} className={`steps__item ${done ? 'steps__item--done' : 'steps__item--now'}`}>
                  <Text className='steps__dot'>{done ? '✓' : i + 1}</Text>
                  <Text>{t(step)}</Text>
                </View>
              )
            })}
          </View>
        )}
        {checkout && (
          <View className='list'>
            <View className='list__head'>
              <Text>
                {t('结账玩家 · {{n}} 位', { n: checkout.seats.length })}
              </Text>
              {showBar ? (
                // 增减（定稿）：作废本次报价、玩家回到计时，回桌况重新选人；后端不支持原地改人
                <Text
                  className='s07__adjust'
                  onClick={async () => {
                    if (busy || !(await confirm(t('增减结账玩家'), t('本次报价作废，玩家回到计时中（开始时间不变），回去重新选人。')))) return
                    setBusy(true)
                    try {
                      await ses.cancelCheckout(checkout.id)
                      nav.backOr(ROUTES.staff.S01Tables)
                    } catch (e) {
                      toast(errorText(e))
                    } finally {
                      setBusy(false)
                    }
                  }}
                >
                  {t('增减')}
                </Text>
              ) : (
                <Text className={`tag ${checkout.status === 'COMPLETED' ? 'tag--success' : checkout.status === 'CANCELLED' ? '' : 'tag--warning'}`}>
                  {checkout.status === 'COMPLETED' ? t('已完成') : checkout.status === 'CANCELLED' ? t('已取消') : t('结账中')}
                </Text>
              )}
            </View>
            <View className='chips' style={{ marginTop: 0 }}>
              {checkout.seats.map((x) => (
                <Text key={x.seat_id} className='chip chip--on'>
                  {x.label}
                </Text>
              ))}
            </View>
            <Text className='muted' style={{ display: 'block', padding: '8px 0 12px' }}>
              {tables.length > 1 ? t('跨桌：{{tables}}', { tables: tables.join(t('、')) }) : tables[0]}
              {endAt ? ` · ${t('截止 {{time}}', { time: clockText(endAt) })}${isNow ? t('（现在）') : ''}` : ''}
            </Text>
            {checkout.status === 'OPEN' && paid && <Text className='muted'>{t('已付清，正在结束玩家…')}</Text>}
          </View>
        )}
        <OrderPanel order={order} can={can} userId={session?.user.id} offset={offset} onChanged={(o) => (setOrder(o), load())} />
        {showBar && (
          <View className='bottom-bar'>
            <Button
              loading={busy || undefined}
              onClick={async () => {
                if (await confirm(t('取消结账'), t('玩家回到计时中，开始时间不变。确认取消？')))
                  await act(() => ses.cancelCheckout(checkoutId), t('已取消结账'))
              }}
            >
              {t('取消结账')}
            </Button>
            <View style={{ flex: 1 }} />
            <Button type='primary' loading={busy || undefined} onClick={() => act(() => ses.renewQuote(checkoutId), t('已按此刻重新报价'))}>
              {t('重新报价')}
            </Button>
          </View>
        )}
      </View>
    )
  }

  // ---------- 列表 ----------
  const userId = session?.user.id ?? cachedUserId()
  return (
    <View className='page'>
      <MessageBell />
      <View className='head' style={{ marginBottom: '12px' }}>
        <Text className='page__title'>{t('收款核销')}</Text>
        <View className='icon-btn' onClick={lookup}>
          <Icon name='scan' size={36} />
        </View>
      </View>
      {member && (
        <CustomerPanel
          panel={member}
          debts={debts}
          can={can}
          onChanged={setMember}
          onClose={() => (setMember(undefined), setDebts(undefined))}
        />
      )}
      {userId && <PendingList userId={userId} />}
      <View className='group'>
        <Text>{t('进行中的结账')}</Text>
      </View>
      <View className='list'>
        {list?.length === 0 && (
          <View className='list__row'>
            <Text className='muted'>{t('没有进行中的结账')}</Text>
          </View>
        )}
        {list?.map((c) => (
          <View key={c.id} className='list__row' onClick={() => nav.to(`${ROUTES.staff.S07Checkout}?id=${c.id}`)}>
            <View className='list__main'>
              <Text className='list__title'>{c.labels.join(t('、'))}</Text>
              <Text className={c.expired ? 'error' : 'muted'}>
                {c.order_code} · {t('{{time}} 发起', { time: clockText(c.requested_at) })}
                {c.paid_fen > 0 ? ` · ${t('已付 {{amount}}', { amount: yuan(c.paid_fen) })}` : ''}
                {c.expired ? ` · ${t('报价已过期')}` : ` · ${dictLabel('txn.order_status', 'QUOTED')}`}
              </Text>
            </View>
            <Text className='list__title'>{yuan(c.total_fen - c.paid_fen)}</Text>
          </View>
        ))}
      </View>
      <TabBar tabs={STAFF_TABS} current={ROUTES.staff.S07Checkout} />
    </View>
  )
}
