import { Button, Text, View } from '@tarojs/components'
import { useDidHide, useDidShow, useRouter } from '@tarojs/taro'
import { useCallback, useEffect, useRef, useState } from 'react'
import { confirm, nav, scan, toast } from '@/adapters'
import CustomerPanel from '@/components/CustomerPanel'
import OrderPanel from '@/components/OrderPanel'
import TabBar from '@/components/TabBar'
import { useSession } from '@/hooks/useSession'
import { ROUTES, STAFF_TABS } from '@/routes'
import { errorText } from '@/services/api'
import { mbr, type MemberPanel } from '@/services/mbr'
import { yuan } from '@/services/money'
import { ses, type Checkout, type CheckoutBrief } from '@/services/ses'
import { clockOffset, clockText } from '@/services/timer'
import { ORDER_STATUS, txn, type Order, type UserDebts } from '@/services/txn'
import { usePageView } from '@/hooks/usePageView'

const POLL_MS = 5000

/**
 * S-07 收款核销（S5a spec §4.3、§4.6）：
 * - 列表：未完成的结账单；扫顾客会员码看顾客面板（会员卡、余额、学生资格、欠款；S5b），扫码只识别身份。
 * - ?id=<结账单>：报价明细、收款、订单码、改价、取消结账、重新报价；付清后玩家自动结束。
 * - ?order=<订单>：单张订单（欠款补缴）。
 */
export default function S07Checkout() {
  usePageView('S-07')
  const { params } = useRouter()
  const checkoutId = params.id ?? ''
  const orderId = params.order ?? ''
  const { can } = useSession({ staff: true })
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
    if (!order) return <View className='page muted'>加载中…</View>
    const open = checkout?.status === 'OPEN'
    const unpaid = order.status === 'QUOTED' && order.paid_fen === 0 && !order.payment_in_progress
    return (
      <View className='page'>
        <Text className='page__title'>{checkout ? '结账' : '订单'}</Text>
        {checkout && (
          <View className='card'>
            <Text className='card__title'>
              {checkout.seats.length} 位 · {checkout.status === 'COMPLETED' ? '已完成' : checkout.status === 'CANCELLED' ? '已取消' : '结账中'}
            </Text>
            {checkout.seats.map((s) => (
              <View key={s.seat_id} className='row'>
                <Text>
                  {s.table_code} {s.label}
                </Text>
                <Text className='muted'>
                  {clockText(s.started_at)} – {s.billing_end_at ? clockText(s.billing_end_at) : ''}
                  {s.end_reason ? `（${s.end_reason}）` : ''}
                </Text>
              </View>
            ))}
            {checkout.status === 'OPEN' && order.status === 'PAID' && <Text className='muted'>已付清，正在结束玩家…</Text>}
          </View>
        )}
        <OrderPanel order={order} can={can} offset={offset} onChanged={(o) => (setOrder(o), load())} />
        {open && can('ses.checkout.assist') && unpaid && (
          <View className='actions'>
            <Button
              loading={busy || undefined}
              onClick={() => act(() => ses.renewQuote(checkoutId), '已按此刻重新报价')}
            >
              重新报价
            </Button>
            <Button
              loading={busy || undefined}
              onClick={async () => {
                if (await confirm('取消结账', '玩家回到计时中，开始时间不变。确认取消？'))
                  await act(() => ses.cancelCheckout(checkoutId), '已取消结账')
              }}
            >
              取消结账
            </Button>
          </View>
        )}
        <Button onClick={() => nav.backOr(ROUTES.staff.S07Checkout)}>返回</Button>
      </View>
    )
  }

  // ---------- 列表 ----------
  return (
    <View className='page'>
      <View className='row'>
        <Text className='page__title'>收款核销</Text>
        <Button size='mini' onClick={lookup}>
          扫会员码
        </Button>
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
      <Text className='muted'>在桌况里选中玩家点“结账”发起；这里是还没付清的结账单。</Text>
      {list?.length === 0 && <View className='card muted'>没有进行中的结账</View>}
      {list?.map((c) => (
        <View key={c.id} className='card' onClick={() => nav.to(`${ROUTES.staff.S07Checkout}?id=${c.id}`)}>
          <View className='row'>
            <Text>{c.labels.join('、')}</Text>
            <Text>{yuan(c.total_fen - c.paid_fen)}</Text>
          </View>
          <Text className={c.expired ? 'error' : 'muted'}>
            {c.order_code} · {clockText(c.requested_at)} 发起
            {c.paid_fen > 0 ? ` · 已付 ${yuan(c.paid_fen)}` : ''}
            {c.expired ? ' · 报价已过期' : ` · ${ORDER_STATUS.QUOTED}`}
          </Text>
        </View>
      ))}
      <TabBar tabs={STAFF_TABS} current={ROUTES.staff.S07Checkout} />
    </View>
  )
}
