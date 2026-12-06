import { Button, Input, Text, View } from '@tarojs/components'
import { useRouter } from '@tarojs/taro'
import { useEffect, useState } from 'react'
import { nav, toast } from '@/adapters'
import ProductPicker from '@/components/ProductPicker'
import { useSession } from '@/hooks/useSession'
import { ROUTES } from '@/routes'
import { errorText } from '@/services/api'
import { yuan } from '@/services/money'
import { shop, type Charge, type ProductOrderResult } from '@/services/shop'
import { usePageView } from '@/hooks/usePageView'

/**
 * 店员代点单（S-03 / 桌况玩家操作进入，S5c spec §4.2）：这位玩家还没结账的点单（可取消，填原因）+ 点单。
 * 下单即付的商品生成订单后去 S-07 收款。
 */
export default function S10Order() {
  usePageView('S-10O')
  const { session, can } = useSession({ staff: true })
  const { params } = useRouter()
  const seatId = params.seat ?? ''
  const label = decodeURIComponent(params.label ?? '')
  const [charges, setCharges] = useState<Charge[]>()
  const [cancelling, setCancelling] = useState<string>()
  const [reason, setReason] = useState('')
  const [busy, setBusy] = useState(false)

  const load = () =>
    shop
      .seatCharges(seatId)
      .then(setCharges)
      .catch((e) => toast(errorText(e)))
  useEffect(() => {
    if (session && seatId) load()
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [session, seatId])

  if (!session || !seatId) return <View className='page muted'>加载中…</View>

  const done = (out: ProductOrderResult) => {
    if (out.order) {
      nav.to(`${ROUTES.staff.S07Checkout}?order=${out.order.id}`)
      return
    }
    toast('已记到结账')
    load()
  }

  const cancel = async (c: Charge) => {
    if (!reason.trim()) return toast('请填写原因')
    setBusy(true)
    try {
      await shop.cancelCharge(c.id, reason.trim())
      toast('已取消')
      setCancelling(undefined)
      setReason('')
      await load()
    } catch (e) {
      toast(errorText(e))
    } finally {
      setBusy(false)
    }
  }

  return (
    <View className='page'>
      <View className='card'>
        <Text className='card__title'>{label} 未结账的点单</Text>
        {charges?.length === 0 && <Text className='muted'>没有</Text>}
        {charges?.map((c) => (
          <View key={c.id}>
            <View className='row'>
              <Text>
                {c.name} ×{c.qty}
              </Text>
              <Text>{yuan(c.unit_price_fen * c.qty)}</Text>
              {can('txn.payment.offline') && cancelling !== c.id && (
                <Button size='mini' onClick={() => (setCancelling(c.id), setReason(''))}>
                  取消
                </Button>
              )}
            </View>
            {cancelling === c.id && (
              <View>
                <Input className='field' maxlength={200} placeholder='取消原因（必填）' value={reason} onInput={(e) => setReason(e.detail.value)} />
                <View className='row'>
                  <Button size='mini' type='primary' loading={busy || undefined} onClick={() => cancel(c)}>
                    确认取消
                  </Button>
                  <Button size='mini' onClick={() => setCancelling(undefined)}>
                    返回
                  </Button>
                </View>
              </View>
            )}
          </View>
        ))}
      </View>
      <ProductPicker seatId={seatId} onDone={done} />
    </View>
  )
}
