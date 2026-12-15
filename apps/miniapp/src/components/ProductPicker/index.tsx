import { Button, Text, View } from '@tarojs/components'
import { useEffect, useState } from 'react'
import { toast } from '@/adapters'
import { useT } from '@/i18n'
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

  if (!catalog) return <View className='muted'>{t('加载中…')}</View>
  if (!catalog.categories.length) return <View className='card center muted'>{t('暂时没有可点的商品')}</View>
  const products = catalog.categories.flatMap((c) => c.products)
  const current = catalog.categories[Math.min(tab, catalog.categories.length - 1)]
  const immediate = new Set(
    catalog.categories.filter((c) => c.pay_timing === 'IMMEDIATE').flatMap((c) => c.products.map((p) => p.id))
  )
  const hasImmediate = Object.keys(cart).some((id) => immediate.has(id))

  const submit = async () => {
    const items = cartItems(cart, products)
    if (!items.length) return toast(t('请先选择商品'))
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
