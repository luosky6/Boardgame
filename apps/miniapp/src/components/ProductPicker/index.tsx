import { Button, Text, View } from '@tarojs/components'
import { useEffect, useState } from 'react'
import { confirm, toast } from '@/adapters'
import PendingNote from '@/components/PendingNote'
import { useT } from '@/i18n'
import { errorText } from '@/services/api'
import { cartCount, cartItems, cartTotal, setQty, timingText, type Cart } from '@/services/cart'
import { yuan } from '@/services/money'
import { pendingOf, productsOp } from '@/services/pending'
import { shop, type Catalog, type ProductOrderResult } from '@/services/shop'

interface Props {
  /** 店员替玩家点单时传玩家 ID；顾客给自己点不传 */
  seatId?: string
  /** 登录的人；没收到结果的点单按人分开存（S38） */
  userId: string
  /** 不再提交上一次点单前读过后台，页面据此刷新自己的列表 */
  onChecked?: () => void
  onDone: (result: ProductOrderResult) => void
}

/** 没收到结果的点单：items 原样重发，text 只用来给人看 */
interface Placed {
  items: Array<{ product_id: string; qty: number }>
  text: string
}

/**
 * 点单（C-09 顾客、店员代点共用，S5c spec §4.2）：分类标签、商品数量、合计、提交。
 * "记到结账"的商品结账时一起付；"下单即付"的商品生成订单，提交后去支付。金额以后端为准。
 */
export default function ProductPicker({ seatId, userId, onDone, onChecked }: Props) {
  const { t } = useT()
  const [catalog, setCatalog] = useState<Catalog>()
  const [tab, setTab] = useState(0)
  const [cart, setCart] = useState<Cart>({})
  const [busy, setBusy] = useState(false)

  useEffect(() => {
    shop
      .catalog()
      .then(setCatalog)
      .catch((e) => toast(errorText(e)))
  }, [])

  const store = pendingOf(userId)
  const op = productsOp(seatId)
  const unsure = store.unsure<Placed>(op)
  const send = (b: Placed, key: string) => shop.placeOrder(b.items, seatId, key)

  const settle = async (sending: Promise<ProductOrderResult>) => {
    setBusy(true)
    try {
      const out = await sending
      setCart({})
      onDone(out)
    } catch (e) {
      toast(store.get(op) ? t('没有收到结果，请先确认') : errorText(e))
    } finally {
      setBusy(false)
    }
  }
  const retry = () => {
    if (busy || store.busy(op)) return
    return settle(store.retry<Placed, ProductOrderResult>(op, send))
  }
  const drop = async () => {
    if (!unsure || busy || store.busy(op)) return
    setBusy(true) // 对话框关掉之前不能点“确认结果”
    try {
      const now = await (seatId ? shop.seatCharges(seatId) : shop.myCharges())
      onChecked?.()
      const content = t('后台现在还没结账的点单：{{list}}。确定后清除提示，不再提交“{{text}}”。', {
        list: now.map((c) => `${c.name} ×${c.qty}`).join(t('、')) || t('没有'),
        text: unsure.body.text
      })
      if (!(await confirm(t('不再提交'), content))) return
      store.drop(op)
    } catch (e) {
      toast(errorText(e))
    } finally {
      setBusy(false)
    }
  }

  if (unsure) return <PendingNote text={unsure.body.text} at={unsure.at} busy={busy} onRetry={retry} onDrop={drop} />
  if (!catalog) return <View className='muted'>{t('加载中…')}</View>
  if (!catalog.categories.length) return <View className='card center muted'>{t('暂时没有可点的商品')}</View>
  const products = catalog.categories.flatMap((c) => c.products)
  const current = catalog.categories[Math.min(tab, catalog.categories.length - 1)]
  const immediate = new Set(
    catalog.categories.filter((c) => c.pay_timing === 'IMMEDIATE').flatMap((c) => c.products.map((p) => p.id))
  )
  const hasImmediate = Object.keys(cart).some((id) => immediate.has(id))

  const submit = () => {
    const items = cartItems(cart, products)
    if (!items.length) return toast(t('请先选择商品'))
    if (store.busy(op)) return toast(t('正在提交，请稍候'))
    const text = items.map((i) => `${products.find((p) => p.id === i.product_id)?.name ?? ''} ×${i.qty}`).join(t('、'))
    return settle(store.submit<Placed, ProductOrderResult>(op, { items, text }, send))
  }

  const count = cartCount(cart)
  return (
    <View>
      <View className='chips chips--scroll'>
        {catalog.categories.map((c, i) => (
          <Text key={c.id} className={`chip ${c.id === current.id ? 'chip--on' : ''}`} onClick={() => setTab(i)}>
            {c.name}
          </Text>
        ))}
      </View>
      {current.pay_timing === 'IMMEDIATE' && (
        <Text className='muted' style={{ display: 'block', margin: '8px 0' }}>
          {timingText(current.pay_timing)}
        </Text>
      )}
      <View className='prods prods--picker'>
        {current.products.map((p) => (
          <View key={p.id} className='prod row'>
            <Text className='list__title'>{p.name}</Text>
            <View className='prod__foot'>
              <Text className='muted'>{yuan(p.price_fen)}</Text>
              <View className='qty'>
                {cart[p.id] ? (
                  <>
                    <View className='qty__btn qty__btn--minus' onClick={() => setCart(setQty(cart, p.id, cart[p.id] - 1, catalog.qty_max))}>
                      −
                    </View>
                    <Text className='qty__num'>{cart[p.id]}</Text>
                  </>
                ) : null}
                <View className={`qty__btn qty__btn--plus ${cart[p.id] ? 'qty__btn--on' : ''}`} onClick={() => setCart(setQty(cart, p.id, (cart[p.id] ?? 0) + 1, catalog.qty_max))}>
                  +
                </View>
              </View>
            </View>
          </View>
        ))}
      </View>
      {hasImmediate && <View className='note'>{t('含“下单即付”的商品，提交后去支付；会员折扣以支付页为准')}</View>}
      <View className='bottom-bar'>
        <View className='list__main'>
          <Text className='muted'>{t('本次 {{n}} 件', { n: count })}</Text>
          <Text className='list__title list__title--lg'>
            {yuan(cartTotal(cart, products))}
          </Text>
        </View>
        <Button className='picker-submit' type='primary' loading={busy || undefined} disabled={busy || !count || undefined} onClick={submit}>
          {seatId ? t('记到结账') : t('提交点单')}
        </Button>
      </View>
    </View>
  )
}
