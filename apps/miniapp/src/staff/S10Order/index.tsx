import { Button, Input, Text, View } from '@tarojs/components'
import { useRouter } from '@tarojs/taro'
import { useEffect, useState } from 'react'
import { nav, toast } from '@/adapters'
import ProductPicker from '@/components/ProductPicker'
import { useT } from '@/i18n'
import { useSession } from '@/hooks/useSession'
import { ROUTES } from '@/routes'
import { truncatedNotice } from '@/services/cart'
import { errorText } from '@/services/api'
import { yuan } from '@/services/money'
import { isoToLocal } from '@/services/reserveTime'
import { shop, type Charge, type ProductOrderResult } from '@/services/shop'
import { usePageView } from '@/hooks/usePageView'
import './index.scss'

/**
 * 店员代点单（S-03 / 桌况玩家操作进入，S5c spec §4.2）：这位玩家还没结账的点单（可取消，填原因）+ 点单。
 * 下单即付的商品生成订单后去 S-07 收款。
 */
export default function S10Order() {
  usePageView('S-10O')
  const { t } = useT()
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
  // 定稿 S-10 代点单：顶栏标题带上玩家称呼
  useEffect(() => {
    if (label) void nav.setTitle(t('代点单 · {{label}}', { label }))
  // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [label])
  useEffect(() => {
    if (session && seatId) load()
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [session, seatId])

  if (!session || !seatId) return <View className='page muted'>{t('加载中…')}</View>

  const done = (out: ProductOrderResult) => {
    const cut = truncatedNotice(out.truncated)
    if (out.order) {
      if (cut) toast(cut)
      nav.to(`${ROUTES.staff.S07Checkout}?order=${out.order.id}`)
      return
    }
    toast(cut ?? t('已记到结账'))
    load()
  }

  const cancel = async (c: Charge) => {
    if (!reason.trim()) return toast(t('请填写原因'))
    setBusy(true)
    try {
      await shop.cancelCharge(c.id, reason.trim())
      toast(t('已取消'))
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
    <View className='page page--with-bar s10o'>
      <View className='list'>
        <View className='list__head'>
          <Text>{t('还没结账的点单')}</Text>
        </View>
        {charges?.length === 0 && (
          <View className='list__row'>
            <Text className='muted'>{t('没有')}</Text>
          </View>
        )}
        {charges?.map((c) => (
          <View key={c.id} className='list__row' style={{ flexWrap: 'wrap' }}>
            <View className='list__main'>
              <Text>
                {c.name} × {c.qty}
              </Text>
              <Text className='muted'>{isoToLocal(c.created_at).time} · {t('已记到结账')}</Text>
            </View>
            <Text className='list__title'>{yuan(c.unit_price_fen * c.qty)}</Text>
            {can('txn.payment.offline') && cancelling !== c.id && (
              <Text className='btn btn--ghost btn--small' onClick={() => (setCancelling(c.id), setReason(''))}>
                {t('取消')}
              </Text>
            )}
            {cancelling === c.id && (
              <View style={{ width: '100%' }}>
                <Input className='field' maxlength={200} placeholder={t('取消原因（必填）')} value={reason} onInput={(e) => setReason(e.detail.value)} />
                <View className='row row--end'>
                  <Button size='mini' type='primary' loading={busy || undefined} onClick={() => cancel(c)}>
                    {t('确认取消')}
                  </Button>
                  <Button size='mini' onClick={() => setCancelling(undefined)}>
                    {t('返回')}
                  </Button>
                </View>
              </View>
            )}
          </View>
        ))}
      </View>
      <ProductPicker seatId={seatId} userId={session.user.id} onDone={done} onChecked={load} />
      <View className='note'>{t('记到结账的点单随玩家一起结；“下单即付”的商品会生成订单，去收款核销页收款。取消已下的点单要填原因。')}</View>
    </View>
  )
}
