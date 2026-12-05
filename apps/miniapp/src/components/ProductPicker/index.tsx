import { Button, Text, View } from '@tarojs/components'
import { useEffect, useState } from 'react'
import { toast } from '@/adapters'
import { errorText } from '@/services/api'
import { cartCount, cartItems, cartTotal, setQty, timingText, type Cart } from '@/services/cart'
import { yuan } from '@/services/money'
import { shop, type Catalog, type ProductOrderResult } from '@/services/shop'

interface Props {
  /** 店员替玩家点单时传玩家 ID；顾客给自己点不传 */
  seatId?: string
  onDone: (result: ProductOrderResult) => void
}

/**
 * 点单（C-09 顾客、店员代点共用，S5c spec §4.2）：分类标签、商品数量、合计、提交。
 * "记到结账"的商品结账时一起付；"下单即付"的商品生成订单，提交后去支付。金额以后端为准。
 */
export default function ProductPicker({ seatId, onDone }: Props) {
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

  if (!catalog) return <View className='muted'>加载中…</View>
  if (!catalog.categories.length) return <View className='card center muted'>暂时没有可点的商品</View>
  const products = catalog.categories.flatMap((c) => c.products)
  const current = catalog.categories[Math.min(tab, catalog.categories.length - 1)]
  const immediate = new Set(
    catalog.categories.filter((c) => c.pay_timing === 'IMMEDIATE').flatMap((c) => c.products.map((p) => p.id))
  )
  const hasImmediate = Object.keys(cart).some((id) => immediate.has(id))

  const submit = async () => {
    const items = cartItems(cart, products)
    if (!items.length) return toast('请先选择商品')
    setBusy(true)
    try {
      const out = await shop.placeOrder(items, seatId)
      setCart({})
      onDone(out)
    } catch (e) {
      toast(errorText(e))
    } finally {
      setBusy(false)
    }
  }

  return (
    <View>
      <View className='tabs'>
        {catalog.categories.map((c, i) => (
          <View
            key={c.id}
            className={`tabs__item${c.id === current.id ? ' tabs__item--active' : ''}`}
            onClick={() => setTab(i)}
          >
            {c.name}
          </View>
        ))}
      </View>
      <View className='card'>
        <Text className='muted'>{timingText(current.pay_timing)}</Text>
        {current.products.map((p) => (
          <View key={p.id} className='row'>
            <View>
              <View>{p.name}</View>
              <Text className='muted'>{yuan(p.price_fen)}</Text>
            </View>
            <View className='qty'>
              {cart[p.id] ? (
                <>
                  <View className='qty__btn' onClick={() => setCart(setQty(cart, p.id, cart[p.id] - 1))}>
                    −
                  </View>
                  <Text>{cart[p.id]}</Text>
                </>
              ) : null}
              <View className='qty__btn' onClick={() => setCart(setQty(cart, p.id, (cart[p.id] ?? 0) + 1))}>
                +
              </View>
            </View>
          </View>
        ))}
      </View>
      <View className='card'>
        <View className='row'>
          <Text>已选 {cartCount(cart)} 件</Text>
          <Text className='card__title'>{yuan(cartTotal(cart, products))}</Text>
        </View>
        {hasImmediate && <Text className='muted'>含“下单即付”的商品，提交后去支付；会员折扣以支付页为准</Text>}
        <Button type='primary' loading={busy || undefined} disabled={busy || undefined} onClick={submit}>
          提交点单
        </Button>
      </View>
    </View>
  )
}
