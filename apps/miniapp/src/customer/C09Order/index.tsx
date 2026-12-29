import { View } from '@tarojs/components'
import { nav, toast } from '@/adapters'
import ProductPicker from '@/components/ProductPicker'
import { useSession } from '@/hooks/useSession'
import { useT } from '@/i18n'
import { ROUTES } from '@/routes'
import { truncatedNotice } from '@/services/cart'
import type { ProductOrderResult } from '@/services/shop'
import { usePageView } from '@/hooks/usePageView'

/**
 * C-09 点单（S5c spec §4.2）：挂到结账的商品记到自己的玩家上（需要在桌）；
 * 下单即付的商品生成订单，跳到 C-07 支付。
 */
export default function C09Order() {
  usePageView('C-09')
  const { t } = useT()
  const { session } = useSession()
  if (!session) return <View className='page muted'>{t('加载中…')}</View>

  const done = (out: ProductOrderResult) => {
    const cut = truncatedNotice(out.truncated)
    if (out.order) {
      if (cut) toast(cut)
      nav.to(`${ROUTES.customer.C07Pay}?code=${out.order.pay_code}`)
      return
    }
    toast(cut ?? t('已下单，结账时一起付'))
    nav.backOr(ROUTES.customer.C06Play)
  }

  return (
    <View className='page page--with-bar'>
      <ProductPicker userId={session.user.id} onDone={done} />
    </View>
  )
}
